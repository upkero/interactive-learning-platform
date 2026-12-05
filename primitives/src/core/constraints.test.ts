import { z } from "zod";
import { expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { primitiveRegistry } from "../registry";
import {
  constraintIssues,
  constraintSpecIssues,
  constraintsSchema,
  type Constraints,
} from "./constraints";
import { buildFrames as array } from "../primitives/array-ops/frames";
import { buildFrames as graph } from "../primitives/graph-messages/frames";
import { buildFrames as state } from "../primitives/state-machine/frames";
import { buildFrames as timeline } from "../primitives/lane-timeline/frames";
import { buildFrames as plot } from "../primitives/param-plot/frames";
import { buildFrames as tree } from "../primitives/tree-ops/frames";
const cases: {
  id: string;
  primitive_id: string;
  params: unknown;
  valid: boolean;
}[] = JSON.parse(
  readFileSync(
    new URL(
      "../../../backend/tests/support/fixtures/primitives/semantic_cases.json",
      import.meta.url
    ),
    "utf8"
  )
).cases;
const builders = {
  "array-ops": array,
  "graph-messages": graph,
  "state-machine": state,
  "lane-timeline": timeline,
  "param-plot": plot,
  "tree-ops": tree,
};
for (const row of cases)
  it(`shared server/client contract: ${row.id}`, () => {
    const definition = primitiveRegistry.find(
      (v) => v.id === row.primitive_id
    )!;
    // Every regression payload is syntactically valid; the relationship rules
    // must reject the bad ones before the server publishes unusable params.
    const parsed = definition.paramsSchema.parse(row.params);
    const spec = definition.paramsSchema.meta()?.["x-grasp-constraints"] as
      Constraints | undefined;
    const issues = spec ? constraintIssues(parsed, spec) : [];
    expect(issues.length === 0).toBe(row.valid);
    const build = () =>
      builders[row.primitive_id as keyof typeof builders](parsed);
    if (row.valid) expect(build().length).toBeGreaterThan(0);
    else expect(build).toThrow();
  });
it("rejects unsupported rule versions rather than ignoring the contract", () => {
  expect(
    constraintIssues({}, { version: 2, rules: [] } as unknown as Constraints)
  ).toHaveLength(1);
});
// @vitest-environment node

const specCases = JSON.parse(
  readFileSync(
    new URL(
      "../../../backend/tests/support/fixtures/primitives/constraint_specs.json",
      import.meta.url
    ),
    "utf8"
  )
).cases as { id: string; spec: unknown; valid: boolean; path?: string }[];
for (const row of specCases)
  it(`shared rule grammar: ${row.id}`, () => {
    const issues = constraintSpecIssues(row.spec);
    expect(issues.length === 0).toBe(row.valid);
    if (row.path)
      expect(issues.some((issue) => issue.startsWith(row.path!))).toBe(true);
  });
it("exports the same rule grammar that validates backend catalogs", () => {
  const schema = JSON.parse(
    readFileSync(
      new URL(
        "../../../backend/resources/primitive-constraints-v1.schema.json",
        import.meta.url
      ),
      "utf8"
    )
  );
  expect(schema).toEqual(z.toJSONSchema(constraintsSchema));
});

it("reports a path instead of throwing on rules referencing an incompatible payload", () => {
  const issues = constraintIssues(
    {},
    {
      version: 1,
      rules: [{ kind: "range", fields: ["x"], lower: "min", upper: "max" }],
    }
  );
  expect(issues.length).toBeGreaterThan(0);
});

const uniqueCases = JSON.parse(
  readFileSync(
    new URL(
      "../../../backend/tests/support/fixtures/primitives/unique_cases.json",
      import.meta.url
    ),
    "utf8"
  )
).cases as { id: string; values: unknown[]; valid: boolean }[];
for (const row of uniqueCases)
  for (const fields of [undefined, ["id"], ["id", "group"]])
    it(`shared JSON uniqueness: ${row.id} / ${fields?.join() ?? "scalar"}`, () => {
      const xs = fields
        ? row.values.map((id) => ({ id, group: "same" }))
        : row.values;
      const issues = constraintIssues(
        { xs },
        { version: 1, rules: [{ kind: "unique", array: "xs", fields }] }
      );
      expect(issues.length === 0).toBe(row.valid);
    });

const comparisonCases = JSON.parse(
  readFileSync(
    new URL(
      "../../../backend/tests/support/fixtures/primitives/comparison_cases.json",
      import.meta.url
    ),
    "utf8"
  )
).cases as {
  id: string;
  params: unknown;
  rule: Constraints["rules"][number];
  issues: string[];
}[];
for (const row of comparisonCases)
  it(`shared JSON comparison: ${row.id}`, () => {
    expect(
      constraintIssues(row.params, { version: 1, rules: [row.rule] })
    ).toEqual(row.issues);
  });
