import {
  childLink,
  type BinaryNode,
  type Link,
  type TreeNode,
  type TreeModel,
  type Trace,
} from "./model";
function toTree(n: BinaryNode | null): TreeNode | null {
  return n
    ? {
        id: `key-${n.key}`,
        keys: [n.key],
        children: [toTree(n.left), toTree(n.right)].filter(
          (v): v is TreeNode => v !== null
        ),
      }
    : null;
}

export function createBst(
  trace: Trace,
  rebalance: (ref: Link) => void = () => {}
): TreeModel {
  let binaryRoot: BinaryNode | null = null;
  const rootLink: Link = {
    get: () => binaryRoot,
    set: (n) => {
      binaryRoot = n;
    },
  };
  function changeBinary(ref: Link, k: number, insert: boolean): void {
    const n = ref.get();
    if (!n) {
      if (insert)
        trace.mutate("insert", [`key-${k}`], () =>
          ref.set({ key: k, left: null, right: null })
        );
      return;
    }
    trace.compare([`key-${n.key}`]);
    if (k < n.key) changeBinary(childLink(n, "left"), k, insert);
    else if (k > n.key) changeBinary(childLink(n, "right"), k, insert);
    else if (!insert) {
      if (!n.left || !n.right)
        trace.mutate("delete", [`key-${k}`], () => ref.set(n.left ?? n.right));
      else {
        const path: Link[] = [childLink(n, "right")];
        while (path.at(-1)!.get()!.left)
          path.push(childLink(path.at(-1)!.get()!, "left"));
        const successor = path.at(-1)!.get()!;
        trace.mutate("replace", [`key-${k}`, `key-${successor.key}`], () => {
          path.at(-1)!.set(successor.right);
          n.key = successor.key;
        });
        for (const link of path.reverse()) rebalance(link);
      }
    }
    rebalance(ref);
  }
  return {
    apply: (op) => changeBinary(rootLink, op.key, op.type === "insert"),
    snapshot: () => toTree(binaryRoot),
  };
}
