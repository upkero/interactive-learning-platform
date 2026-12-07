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
function field(row: unknown, key?: string): unknown {
  if (!key) return row;
  if (typeof row !== "object" || row === null || Array.isArray(row))
    throw new TypeError("constraint row must be an object");
  return Object.hasOwn(row, key) ? (row as Row)[key] : undefined;
}

function rows(data: Row, path?: string): unknown[] {
  if (!path) return [data];
  const items = field(data, path);
  if (items === undefined) return [];
  if (!Array.isArray(items))
    throw new TypeError("constraint rows must be an array");
  return items;
}

const isNumber = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value);

const scalarKey = (value: unknown): string => {
  if (
    value === null ||
    typeof value === "boolean" ||
    typeof value === "string" ||
    isNumber(value)
  )
    return JSON.stringify(value);
  throw new TypeError("constraint field must be a JSON scalar");
};

export function constraintIssues(input: unknown, spec: Constraints): string[] {
  const malformed = constraintSpecIssues(spec);
  if (malformed.length) return malformed;
  const data = { ...spec.defaults, ...(input as Row) };
  const issues: string[] = [];
  for (const [ruleIndex, rule] of spec.rules.entries()) {
    if (rule.when && field(data, rule.when.field) !== rule.when.equals)
      continue;
    try {
      const items = rows(data, rule.array);
      const fields = "fields" in rule ? (rule.fields ?? []) : [];
      const at = rule.array ?? "params";
      if (rule.kind === "unique") {
        const keys = items.map((item) =>
          fields.length
            ? JSON.stringify(fields.map((key) => scalarKey(field(item, key))))
            : scalarKey(item)
        );
        if (new Set(keys).size !== keys.length)
          issues.push(`${at}: values must be unique`);
      } else if (rule.kind === "references") {
        const targets = new Set(
          rows(data, rule.target).map((item) =>
            scalarKey(field(item, rule.targetKey))
          )
        );
        items.forEach((item, i) => {
          for (const key of fields)
            if (!targets.has(scalarKey(field(item, key))))
              issues.push(`${at}.${i}.${key}: unknown reference`);
        });
      } else if (rule.kind === "distinct") {
        items.forEach((item, i) => {
          if (
            scalarKey(field(item, fields[0])) ===
            scalarKey(field(item, fields[1]))
          )
            issues.push(`${at}.${i}: endpoints must differ`);
        });
      } else if (rule.kind === "linked") {
        const pair = (item: unknown) =>
          JSON.stringify(
            fields.map((key) => scalarKey(field(item, key))).sort()
          );
        const links = new Set(rows(data, rule.target).map(pair));
        items.forEach((item, i) => {
          if (!links.has(pair(item)))
            issues.push(`${at}.${i}: message needs a link`);
        });
      } else if (rule.kind === "less") {
        items.forEach((item, i) => {
          const lower = field(item, rule.lower);
          const upper = field(item, rule.upper);
          if (!(isNumber(lower) && isNumber(upper) && lower < upper))
            issues.push(
              `${at}.${i}: ${rule.lower} must be less than ${rule.upper}`
            );
        });
      } else if (rule.kind === "range") {
        items.forEach((item, i) => {
          const value = field(item, fields[0]);
          const lower = field(data, rule.lower);
          const upper = field(data, rule.upper);
          if (
            !isNumber(value) ||
            !isNumber(lower) ||
            !isNumber(upper) ||
            value < lower ||
            value > upper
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
