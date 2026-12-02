// @vitest-environment node
import { expect, it } from "vitest";
import fc from "fast-check";
import { buildFrames, type TreeNode } from "./frames";
import { paramsSchema, type Params } from "./schema";
function keys(n: TreeNode | null): number[] {
  return n ? [...n.keys, ...n.children.flatMap(keys)] : [];
}
function valid(
  root: TreeNode | null,
  kind: Params["kind"],
  order: number,
  settled = true
) {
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
      expect(n.keys.length).toBeLessThan(settled ? order : order + 1);
      expect(n.keys.length).toBeGreaterThanOrEqual(
        settled ? (n === root ? 1 : Math.ceil(order / 2) - 1) : 0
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
        if (settled) expect(c.keys[0]).toBeGreaterThanOrEqual(n.keys[0]);
        visit(c);
      }
      return 0;
    }
    const l = n.children.filter((c) => c.keys[0] < n.keys[0]),
      r = n.children.filter((c) => c.keys[0] > n.keys[0]);
    expect(l.length).toBeLessThanOrEqual(1);
    expect(r.length).toBeLessThanOrEqual(1);
    expect(l.length + r.length).toBe(n.children.length);
    const hl = l[0] ? visit(l[0], min, n.keys[0], depth + 1) : 0,
      hr = r[0] ? visit(r[0], n.keys[0], max, depth + 1) : 0;
    if (kind === "avl" && settled)
      expect(Math.abs(hl - hr)).toBeLessThanOrEqual(1);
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
          const prefixes = [[...initial].sort((a, b) => a - b)];
          const model = new Set(initial);
          for (const op of operations) {
            if (op.type === "insert") model.add(op.key);
            else model.delete(op.key);
            prefixes.push([...model].sort((a, b) => a - b));
          }
          const applied = new Set<number>();
          for (const [i, frame] of f.entries()) {
            valid(frame.root, kind, order, frame.settled);
            uniqueIds(frame.root);
            const actual = keys(frame.root).sort((a, b) => a - b);
            if (frame.operationIndex === undefined)
              expect(actual).toEqual(prefixes[0]);
            else {
              const at = frame.operationIndex;
              expect([prefixes[at], prefixes[at + 1]]).toContainEqual(actual);
              if (JSON.stringify(actual) === JSON.stringify(prefixes[at + 1]))
                applied.add(at);
              if (applied.has(at) || frame.settled)
                expect(actual).toEqual(prefixes[at + 1]);
            }
            expect(frame.positions.map((n) => n.id).sort()).toEqual(
              collectIds(frame.root).sort()
            );
            const edges: string[] = [];
            const links = (n: TreeNode) =>
              n.children.forEach((c) => {
                edges.push(`${n.id}/${c.id}`);
                links(c);
              });
            if (frame.root) links(frame.root);
            expect(
              frame.positions
                .filter((n) => n.parent)
                .map((n) => `${n.parent}/${n.id}`)
                .sort()
            ).toEqual(edges.sort());
            expect(
              frame.positions.every(
                (n) => Number.isFinite(n.x) && Number.isFinite(n.y)
              )
            ).toBe(true);
            if (frame.phase === "before") {
              expect(f[i + 1].phase).toBe("after");
              expect(f[i + 1].captionKey).toBe(frame.captionKey);
              expect(f[i + 1].root).not.toEqual(frame.root);
            }
            if (kind === "heap") {
              const indices: number[] = [];
              const walk = (n: TreeNode, at: number) => {
                indices.push(at);
                n.children.forEach((c, j) => walk(c, 2 * at + j + 1));
              };
              if (frame.root) walk(frame.root, 0);
              expect(indices.sort((a, b) => a - b)).toEqual(
                Array.from({ length: indices.length }, (_, j) => j)
              );
            }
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
  }, 30000);
function uniqueIds(n: TreeNode | null) {
  const ids: string[] = [];
  function visit(v: TreeNode) {
    ids.push(v.id);
    v.children.forEach(visit);
  }
  if (n) visit(n);
  expect(new Set(ids).size).toBe(ids.length);
  const allKeys = keys(n);
  expect(new Set(allKeys).size).toBe(allKeys.length);
}
function collectIds(n: TreeNode | null): string[] {
  return n ? [n.id, ...n.children.flatMap(collectIds)] : [];
}

const levelKeys = (root: TreeNode | null): number[] => {
  const queue = root ? [root] : [],
    out: number[] = [];
  while (queue.length) {
    const n = queue.shift()!;
    out.push(...n.keys);
    queue.push(...n.children);
  }
  return out;
};
it("records both rotations of LR/RL on the actual reattached subtree", () => {
  for (const [initial, key, actions] of [
    [[3, 1], 2, ["rotate-left", "rotate-right"]],
    [[1, 3], 2, ["rotate-right", "rotate-left"]],
  ] as const) {
    const f = buildFrames(
      paramsSchema.parse({
        kind: "avl",
        keys: [...initial],
        operations: [{ type: "insert", key }],
      })
    );
    const rotations = f.filter(
      (v) => v.phase === "after" && v.captionKey.includes("rotate")
    );
    expect(rotations.map((v) => v.captionKey)).toEqual(
      actions.map((a) => `tree-ops.${a}`)
    );
    expect(levelKeys(rotations[0].root)).toEqual(
      initial[0] === 3 ? [3, 2, 1] : [1, 2, 3]
    );
    expect(levelKeys(rotations[1].root)).toEqual([2, 1, 3]);
    expect(f.at(-1)!.settled).toBe(true);
  }
});
it("exposes each heap swap rather than replaying the old heap", () => {
  const f = buildFrames(
    paramsSchema.parse({
      kind: "heap",
      keys: [5, 9, 7],
      operations: [{ type: "insert", key: 1 }],
    })
  );
  expect(
    f.filter((v) => v.phase === "after").map((v) => levelKeys(v.root))
  ).toEqual([
    [5, 9, 7, 1],
    [5, 1, 7, 9],
    [1, 5, 7, 9],
  ]);
  const down = buildFrames(
    paramsSchema.parse({
      kind: "heap",
      keys: [1, 2, 3, 4, 5, 6, 7],
      operations: [{ type: "delete", key: 1 }],
    })
  );
  expect(
    down.filter((v) => v.phase === "after").map((v) => levelKeys(v.root))
  ).toEqual([
    [7, 2, 3, 4, 5, 6],
    [2, 7, 3, 4, 5, 6],
    [2, 4, 3, 7, 5, 6],
  ]);
});
it("shows B-tree overflow, promotion, borrowing, merge and root collapse", () => {
  const f = buildFrames(
    paramsSchema.parse({
      kind: "btree",
      order: 3,
      keys: [1, 2],
      operations: [{ type: "insert", key: 3 }],
    })
  );
  const at = f.findIndex(
    (v) => v.captionKey === "tree-ops.split" && v.phase === "before"
  );
  expect(f[at].root!.keys).toEqual([1, 2, 3]);
  expect(f[at + 1].root!.keys).toEqual([2]);
  expect(f[at + 1].root!.children.map((c) => c.keys)).toEqual([[1], [3]]);
  const borrow = buildFrames(
    paramsSchema.parse({
      kind: "btree",
      order: 3,
      keys: [1, 2, 3, 4],
      operations: [{ type: "delete", key: 1 }],
    })
  );
  const borrowed = borrow.find(
    (v) => v.captionKey === "tree-ops.borrow" && v.phase === "after"
  )!;
  expect(borrowed.root!.keys).toEqual([3]);
  expect(borrowed.root!.children.map((c) => c.keys)).toEqual([[2], [4]]);
  const merge = buildFrames(
    paramsSchema.parse({
      kind: "btree",
      order: 3,
      keys: [1, 2, 3],
      operations: [{ type: "delete", key: 1 }],
    })
  );
  expect(
    merge.find((v) => v.captionKey === "tree-ops.merge" && v.phase === "after")!
      .root!.keys
  ).toEqual([]);
  expect(
    merge.find(
      (v) => v.captionKey === "tree-ops.collapse" && v.phase === "after"
    )!.root!.keys
  ).toEqual([2, 3]);
});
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
          for (const frame of f) valid(frame.root, kind, order, frame.settled);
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
}, 30000);
