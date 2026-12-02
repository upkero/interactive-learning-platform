/** Portable cross-field rules, exported as data in the published JSON Schema.
 * Keep this interpreter in parity with the backend primitive_params validator.
 * No formulas, predicates or executable model-provided code are accepted.
 */
export interface Constraint {
  kind:
    | "unique"
    | "references"
    | "distinct"
    | "linked"
    | "less"
    | "range"
    | "forbidden"
    | "flag";
  array?: string;
  fields?: string[];
  target?: string;
  targetKey?: string;
  lower?: string;
  upper?: string;
  values?: string[];
  when?: { field: string; equals: string };
}
export interface Constraints {
  version: 1;
  defaults?: Record<string, unknown>;
  rules: Constraint[];
}
type Row = Record<string, unknown>;
const rows = (data: Row, path?: string): unknown[] =>
  path ? ((data[path] as unknown[] | undefined) ?? []) : [data];
const field = (row: unknown, key?: string): unknown =>
  key ? (row as Row)[key] : row;

export function constraintIssues(input: unknown, spec: Constraints): string[] {
  if (spec.version !== 1) return ["Unsupported constraint version."];
  const data = { ...spec.defaults, ...(input as Row) };
  const issues: string[] = [];
  for (const rule of spec.rules) {
    if (rule.when && data[rule.when.field] !== rule.when.equals) continue;
    const items = rows(data, rule.array);
    const fields = rule.fields ?? [];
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
          value < (data[rule.lower!] as number) ||
          value > (data[rule.upper!] as number)
        )
          issues.push(`${at}.${i}: point is outside the domain`);
      });
    } else if (rule.kind === "forbidden") {
      items.forEach((item, i) => {
        if (rule.values!.includes(field(item, fields[0]) as string))
          issues.push(`${at}.${i}: reserved identifier`);
      });
    } else if (rule.kind === "flag") {
      items.forEach((item, i) => {
        const condition = field(item, fields[0]);
        if (
          condition !== undefined &&
          (field(item, fields[1]) ?? false) !==
            rule.values!.includes(condition as string)
        )
          issues.push(`${at}.${i}: outcome contradicts the stated condition`);
      });
    } else issues.push(`${at}: unsupported constraint`);
  }
  return issues;
}

export function assertConstraints(input: unknown, spec: Constraints): void {
  const issues = constraintIssues(input, spec);
  if (issues.length) throw new Error(issues.join("; "));
}
