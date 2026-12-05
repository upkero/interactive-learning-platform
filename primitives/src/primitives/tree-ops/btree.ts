import type { TreeNode, TreeModel, Trace } from "./model";
interface BNode {
  id: string;
  keys: number[];
  children: BNode[];
}
function bSnapshot(n: BNode): TreeNode {
  return { id: n.id, keys: [...n.keys], children: n.children.map(bSnapshot) };
}

export function createBtree(order: number, trace: Trace): TreeModel {
  let nextId = 0;
  const node = (keys: number[] = [], children: BNode[] = []): BNode => ({
    id: `b-${nextId++}`,
    keys,
    children,
  });
  let bRoot = node();
  const min = Math.ceil(order / 2) - 1;
  function splitRaw(parent: BNode, i: number) {
    const child = parent.children[i],
      mid = Math.floor(child.keys.length / 2),
      promoted = child.keys[mid];
    const right = node(
      child.keys.slice(mid + 1),
      child.children.slice(mid + 1)
    );
    child.keys = child.keys.slice(0, mid);
    child.children = child.children.slice(0, mid + 1);
    parent.keys.splice(i, 0, promoted);
    parent.children.splice(i + 1, 0, right);
  }
  function insertB(n: BNode, k: number) {
    trace.compare([n.id]);
    let i = 0;
    while (i < n.keys.length && n.keys[i] < k) i++;
    if (n.keys[i] === k) return;
    if (!n.children.length)
      trace.mutate("insert", [n.id], () => {
        n.keys.splice(i, 0, k);
      });
    else {
      insertB(n.children[i], k);
      if (n.children[i].keys.length >= order)
        trace.mutate("split", [n.id, n.children[i].id], () => splitRaw(n, i));
    }
  }
  function repair(n: BNode, i: number) {
    const c = n.children[i];
    if (c.keys.length >= min) return;
    const left = n.children[i - 1],
      right = n.children[i + 1];
    if (left && left.keys.length > min)
      trace.mutate("borrow", [n.id, left.id, c.id], () => {
        c.keys.unshift(n.keys[i - 1]);
        n.keys[i - 1] = left.keys.pop()!;
        if (left.children.length) c.children.unshift(left.children.pop()!);
      });
    else if (right && right.keys.length > min)
      trace.mutate("borrow", [n.id, right.id, c.id], () => {
        c.keys.push(n.keys[i]);
        n.keys[i] = right.keys.shift()!;
        if (right.children.length) c.children.push(right.children.shift()!);
      });
    else if (left)
      trace.mutate("merge", [n.id, left.id, c.id], () => {
        left.keys.push(n.keys[i - 1], ...c.keys);
        left.children.push(...c.children);
        n.keys.splice(i - 1, 1);
        n.children.splice(i, 1);
      });
    else if (right)
      trace.mutate("merge", [n.id, right.id, c.id], () => {
        c.keys.push(n.keys[i], ...right.keys);
        c.children.push(...right.children);
        n.keys.splice(i, 1);
        n.children.splice(i + 1, 1);
      });
  }
  function removeB(n: BNode, k: number) {
    trace.compare([n.id]);
    let i = 0;
    while (i < n.keys.length && n.keys[i] < k) i++;
    if (n.keys[i] === k) {
      if (!n.children.length)
        trace.mutate("delete", [n.id], () => {
          n.keys.splice(i, 1);
        });
      else {
        let predecessor = n.children[i];
        const path = [{ parent: n, index: i }];
        while (predecessor.children.length) {
          const index = predecessor.children.length - 1;
          path.push({ parent: predecessor, index });
          predecessor = predecessor.children[index];
        }
        trace.mutate("replace", [n.id, predecessor.id], () => {
          n.keys[i] = predecessor.keys.pop()!;
        });
        for (const { parent, index } of path.reverse()) repair(parent, index);
      }
    } else if (n.children.length) {
      removeB(n.children[i], k);
      repair(n, i);
    }
  }
  return {
    snapshot: () =>
      bRoot.keys.length || bRoot.children.length ? bSnapshot(bRoot) : null,
    apply(op) {
      if (op.type === "insert") {
        insertB(bRoot, op.key);
        if (bRoot.keys.length >= order)
          trace.mutate("split", [bRoot.id], () => {
            bRoot = node([], [bRoot]);
            splitRaw(bRoot, 0);
          });
      } else {
        removeB(bRoot, op.key);
        if (!bRoot.keys.length && bRoot.children.length)
          trace.mutate("collapse", [bRoot.id, bRoot.children[0].id], () => {
            bRoot = bRoot.children[0];
          });
      }
    },
  };
}
