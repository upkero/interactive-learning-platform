import { expect, it } from "vitest";
import fc from "fast-check";
import { buildFrames, type TreeNode } from "./frames";
import { paramsSchema, type Params } from "./schema";
function keys(n: TreeNode | null): number[] {
  return n ? [...n.keys, ...n.children.flatMap(keys)] : [];
}
function valid(root: TreeNode | null, kind: Params["kind"], order: number) {
  const depths: number[] = [];
  const visit = (
    n: TreeNode,
    min = -Infinity,
    max = Infinity,
    depth = 0
  ): number => {
    expect(n.keys.every((k) => k > min && k < max)).toBe(true);
    expect([...n.keys].sort((a, b) => a - b)).toEqual(n.keys);
    if (kind === "btree") {
      expect(n.keys.length).toBeLessThan(order);
      expect(n.keys.length).toBeGreaterThanOrEqual(
        n === root ? 1 : Math.ceil(order / 2) - 1
      );
      if (n.children.length) {
        expect(n.children.length).toBe(n.keys.length + 1);
        n.children.forEach((c, i) =>
          visit(
            c,
            i ? n.keys[i - 1] : min,
            i < n.keys.length ? n.keys[i] : max,
            depth + 1
          )
        );
      } else depths.push(depth);
      return 0;
    }
    expect(n.keys).toHaveLength(1);
    if (kind === "heap") {
      expect(n.children.length).toBeLessThanOrEqual(2);
      for (const c of n.children) {
        expect(c.keys[0]).toBeGreaterThanOrEqual(n.keys[0]);
        visit(c);
      }
      return 0;
    }
    const l = n.children.filter((c) => c.keys[0] < n.keys[0]),
      r = n.children.filter((c) => c.keys[0] > n.keys[0]);
    expect(l.length).toBeLessThanOrEqual(1);
    expect(r.length).toBeLessThanOrEqual(1);
    const hl = l[0] ? visit(l[0], min, n.keys[0], depth + 1) : 0,
      hr = r[0] ? visit(r[0], n.keys[0], max, depth + 1) : 0;
    if (kind === "avl") expect(Math.abs(hl - hr)).toBeLessThanOrEqual(1);
    return 1 + Math.max(hl, hr);
  };
  if (root) visit(root);
  if (kind === "btree") expect(new Set(depths).size).toBeLessThanOrEqual(1);
}
const key = fc.integer({ min: -20, max: 20 });
for (const kind of ["bst", "avl", "heap", "btree"] as const)
  it(`${kind}: maintains invariants on every frame and matches independent set operations`, () => {
    fc.assert(
      fc.property(
        fc.uniqueArray(key, { maxLength: 15 }),
        fc.array(
          fc.record({
            type: fc.constantFrom("insert" as const, "delete" as const),
            key,
          }),
          { minLength: 1, maxLength: 6 }
        ),
        fc.integer({ min: 3, max: 5 }),
        (initial, operations, order) => {
          const p = paramsSchema.parse({
            kind,
            keys: initial,
            operations,
            order,
            predictQuestions: 10,
          });
          const f = buildFrames(p);
          expect(f.length).toBeLessThanOrEqual(200);
          expect(buildFrames(p)).toEqual(f);
          const result = new Set(initial);
          for (const op of operations)
            if (op.type === "insert") result.add(op.key);
            else result.delete(op.key);
          expect(keys(f.at(-1)!.root).sort((a, b) => a - b)).toEqual(
            [...result].sort((a, b) => a - b)
          );
          for (const [i, frame] of f.entries()) {
            valid(frame.root, kind, order);
            uniqueIds(frame.root);
            if (frame.question)
              expect(frame.question.correctId).toBe(
                JSON.stringify(frame.root?.keys ?? []) !==
                  JSON.stringify(f[i + 1].root?.keys ?? [])
                  ? "yes"
                  : "no"
              );
          }
        }
      ),
      { numRuns: 350 }
    );
  });
function uniqueIds(n: TreeNode | null) {
  const ids: string[] = [];
  function visit(v: TreeNode) {
    ids.push(v.id);
    v.children.forEach(visit);
  }
  if (n) visit(n);
  expect(new Set(ids).size).toBe(ids.length);
}
it("covers empty roots, AVL double rotations, heap repair and B-tree root collapse", () => {
  for (const kind of ["bst", "avl", "heap", "btree"] as const)
    for (let order = 3; order <= 5; order++)
      for (let n = 1; n <= 15; n++) {
        const initial = Array.from({ length: n }, (_, i) => i),
          operations = initial
            .slice(0, 6)
            .map((key) => ({ type: "delete" as const, key }));
        for (const values of [initial, [...initial].reverse()]) {
          const f = buildFrames(
            paramsSchema.parse({ kind, keys: values, operations, order })
          );
          for (const frame of f) valid(frame.root, kind, order);
        }
      }
  for (const input of [
    [3, 1],
    [1, 3],
    [3, 2],
    [1, 2],
  ])
    valid(
      buildFrames(
        paramsSchema.parse({
          kind: "avl",
          keys: input,
          operations: [{ type: "insert", key: 2 }],
        })
      ).at(-1)!.root,
      "avl",
      3
    );
  expect(() =>
    buildFrames(
      paramsSchema.parse({
        kind: "bst",
        keys: [1, 1],
        operations: [{ type: "delete", key: 1 }],
      })
    )
  ).toThrow();
});
