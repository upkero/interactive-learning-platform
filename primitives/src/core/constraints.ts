/** Portable cross-field rules, exported as data in the published JSON Schema.
 * Keep this interpreter in parity with the backend primitive_params validator.
 * No formulas, predicates or executable model-provided code are accepted.
 */
import { z } from "zod";
const name = z.string().min(1);
const base = {
  array: name.optional(),
  when: z.object({ field: name, equals: z.string() }).strict().optional(),
};
const pair = z.tuple([name, name]);
export const constraintSchema = z.discriminatedUnion("kind", [
  z
    .object({
      ...base,
      kind: z.literal("unique"),
      array: name,
      fields: z.array(name).min(1).optional(),
    })
    .strict(),
  z
    .object({
      ...base,
      kind: z.literal("references"),
      fields: z.array(name).min(1),
      target: name,
      targetKey: name.optional(),
    })
    .strict(),
  z.object({ ...base, kind: z.literal("distinct"), fields: pair }).strict(),
  z
    .object({ ...base, kind: z.literal("linked"), fields: pair, target: name })
    .strict(),
  z
    .object({ ...base, kind: z.literal("less"), lower: name, upper: name })
    .strict(),
  z
    .object({
      ...base,
      kind: z.literal("range"),
      fields: z.tuple([name]),
      lower: name,
      upper: name,
    })
    .strict(),
  z
    .object({
      ...base,
      kind: z.literal("forbidden"),
      fields: z.tuple([name]),
      values: z.array(z.string()).min(1),
    })
    .strict(),
  z
    .object({
      ...base,
      kind: z.literal("flag"),
      fields: pair,
      values: z.array(z.string()).min(1),
    })
    .strict(),
]);
export const constraintsSchema = z
  .object({
    version: z.literal(1),
    defaults: z.record(z.string(), z.json()).optional(),
    rules: z.array(constraintSchema),
  })
  .strict();
export type Constraint = z.infer<typeof constraintSchema>;
export type Constraints = z.infer<typeof constraintsSchema>;
/** Catalog metadata is untrusted at runtime, even when authoring uses typed rules. */
export function constraintSpecIssues(spec: unknown): string[] {
  const parsed = constraintsSchema.safeParse(spec);
  return parsed.success
    ? []
    : parsed.error.issues.map(
        (issue) =>
          `x-grasp-constraints${issue.path.length ? "." + issue.path.join(".") : ""}: ${issue.message}`
      );
}
type Row = Record<string, unknown>;
const rows = (data: Row, path?: string): unknown[] =>
  path ? ((data[path] as unknown[] | undefined) ?? []) : [data];
const field = (row: unknown, key?: string): unknown =>
  key ? (row as Row)[key] : row;

export function constraintIssues(input: unknown, spec: Constraints): string[] {
  const malformed = constraintSpecIssues(spec);
  if (malformed.length) return malformed;
  const data = { ...spec.defaults, ...(input as Row) };
  const issues: string[] = [];
  for (const [ruleIndex, rule] of spec.rules.entries()) {
    if (rule.when && data[rule.when.field] !== rule.when.equals) continue;
    try {
      const items = rows(data, rule.array);
      const fields = "fields" in rule ? (rule.fields ?? []) : [];
      const at = rule.array ?? "params";
      if (rule.kind === "unique") {
        const keys = items.map((item) =>
          JSON.stringify(
            fields.length ? fields.map((key) => field(item, key)) : item
          )
        );
        if (new Set(keys).size !== keys.length)
          issues.push(`${at}: values must be unique`);
      } else if (rule.kind === "references") {
        const targets = new Set(
          rows(data, rule.target).map((item) => field(item, rule.targetKey))
        );
        items.forEach((item, i) => {
          for (const key of fields)
            if (!targets.has(field(item, key)))
              issues.push(`${at}.${i}.${key}: unknown reference`);
        });
      } else if (rule.kind === "distinct") {
        items.forEach((item, i) => {
          if (field(item, fields[0]) === field(item, fields[1]))
            issues.push(`${at}.${i}: endpoints must differ`);
        });
      } else if (rule.kind === "linked") {
        const pair = (item: unknown) =>
          JSON.stringify(fields.map((key) => field(item, key)).sort());
        const links = new Set(rows(data, rule.target).map(pair));
        items.forEach((item, i) => {
          if (!links.has(pair(item)))
            issues.push(`${at}.${i}: message needs a link`);
        });
      } else if (rule.kind === "less") {
        items.forEach((item, i) => {
          if (
            !(
              (field(item, rule.lower) as number) <
              (field(item, rule.upper) as number)
            )
          )
            issues.push(
              `${at}.${i}: ${rule.lower} must be less than ${rule.upper}`
            );
        });
      } else if (rule.kind === "range") {
        items.forEach((item, i) => {
          const value = field(item, fields[0]) as number;
          if (
            typeof value !== "number" ||
            typeof data[rule.lower] !== "number" ||
            typeof data[rule.upper] !== "number" ||
            value < (data[rule.lower] as number) ||
            value > (data[rule.upper] as number)
          )
            issues.push(`${at}.${i}: point is outside the domain`);
        });
      } else if (rule.kind === "forbidden") {
        items.forEach((item, i) => {
          if (rule.values.includes(field(item, fields[0]) as string))
            issues.push(`${at}.${i}: reserved identifier`);
        });
      } else if (rule.kind === "flag") {
        items.forEach((item, i) => {
          const condition = field(item, fields[0]);
          if (
            condition !== undefined &&
            (field(item, fields[1]) ?? false) !==
              rule.values.includes(condition as string)
          )
            issues.push(`${at}.${i}: outcome contradicts the stated condition`);
        });
      } else issues.push(`${at}: unsupported constraint`);
    } catch {
      issues.push(
        `x-grasp-constraints.rules.${ruleIndex}: incompatible parameter shape`
      );
    }
  }
  return issues;
}

export function assertConstraints(input: unknown, spec: Constraints): void {
  const issues = constraintIssues(input, spec);
  if (issues.length) throw new Error(issues.join("; "));
}
