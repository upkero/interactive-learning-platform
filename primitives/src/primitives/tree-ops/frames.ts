import { hierarchy, tree } from "d3-hierarchy";
import type { Frame } from "../../core/types";
import { binary, finish, unique } from "../shared/model";
import { paramsSchema, type Params } from "./schema";

interface BinaryNode {
  key: number;
  left: BinaryNode | null;
  right: BinaryNode | null;
}
interface BNode {
  id: string;
  keys: number[];
  children: BNode[];
}
export interface TreeNode {
  id: string;
  keys: number[];
  children: TreeNode[];
}
export interface TreeFrame extends Frame {
  root: TreeNode | null;
  positions: { id: string; x: number; y: number; parent?: string }[];
  active?: string;
  operation?: Params["operations"][number];
}
const height = (n: BinaryNode | null): number =>
  n ? 1 + Math.max(height(n.left), height(n.right)) : 0;
function rotateRight(n: BinaryNode, events: string[]): BinaryNode {
  events.push("rotate-right");
  const l = n.left!;
  n.left = l.right;
  l.right = n;
  return l;
}
function rotateLeft(n: BinaryNode, events: string[]): BinaryNode {
  events.push("rotate-left");
  const r = n.right!;
  n.right = r.left;
  r.left = n;
  return r;
}
function balance(n: BinaryNode, avl: boolean, events: string[]): BinaryNode {
  if (!avl) return n;
  const delta = height(n.left) - height(n.right);
  if (delta > 1) {
    if (height(n.left!.left) < height(n.left!.right))
      n.left = rotateLeft(n.left!, events);
    return rotateRight(n, events);
  }
  if (delta < -1) {
    if (height(n.right!.right) < height(n.right!.left))
      n.right = rotateRight(n.right!, events);
    return rotateLeft(n, events);
  }
  return n;
}
function change(
  n: BinaryNode | null,
  k: number,
  insert: boolean,
  avl: boolean,
  events: string[]
): BinaryNode | null {
  if (!n) return insert ? { key: k, left: null, right: null } : null;
  if (k < n.key) n.left = change(n.left, k, insert, avl, events);
  else if (k > n.key) n.right = change(n.right, k, insert, avl, events);
  else if (!insert) {
    if (!n.left) return n.right;
    if (!n.right) return n.left;
    let next = n.right;
    while (next.left) next = next.left;
    n.key = next.key;
    n.right = change(n.right, next.key, false, avl, events);
  }
  return balance(n, avl, events);
}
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
function heapTree(a: number[], i = 0): TreeNode | null {
  if (i >= a.length) return null;
  return {
    id: `key-${a[i]}`,
    keys: [a[i]],
    children: [heapTree(a, i * 2 + 1), heapTree(a, i * 2 + 2)].filter(
      (v): v is TreeNode => v !== null
    ),
  };
}
function up(a: number[], i: number, events: string[]) {
  while (i > 0) {
    const parent = Math.floor((i - 1) / 2);
    if (a[parent] <= a[i]) break;
    events.push("sift-up");
    [a[i], a[parent]] = [a[parent], a[i]];
    i = parent;
  }
}
function down(a: number[], i: number, events: string[]) {
  while (i * 2 + 1 < a.length) {
    let c = i * 2 + 1;
    if (c + 1 < a.length && a[c + 1] < a[c]) c++;
    if (a[i] <= a[c]) break;
    events.push("sift-down");
    [a[i], a[c]] = [a[c], a[i]];
    i = c;
  }
}
function bSnapshot(n: BNode): TreeNode {
  return { id: n.id, keys: [...n.keys], children: n.children.map(bSnapshot) };
}
export function buildFrames(input: Params): TreeFrame[] {
  const p = paramsSchema.parse(input);
  let events: string[] = [];
  unique(p.keys);
  let binaryRoot: BinaryNode | null = null;
  const heap: number[] = [];
  let nextId = 0;
  const node = (keys: number[] = [], children: BNode[] = []): BNode => ({
    id: `b-${nextId++}`,
    keys,
    children,
  });
  let bRoot = node();
  const min = Math.ceil(p.order / 2) - 1;
  function split(parent: BNode, i: number) {
    events.push("split");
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
    let i = 0;
    while (i < n.keys.length && n.keys[i] < k) i++;
    if (n.keys[i] === k) return;
    if (!n.children.length) n.keys.splice(i, 0, k);
    else {
      insertB(n.children[i], k);
      if (n.children[i].keys.length >= p.order) split(n, i);
    }
  }
  function repair(n: BNode, i: number) {
    const c = n.children[i];
    if (c.keys.length >= min) return;
    const left = n.children[i - 1],
      right = n.children[i + 1];
    if (left && left.keys.length > min) {
      events.push("borrow");
      c.keys.unshift(n.keys[i - 1]);
      n.keys[i - 1] = left.keys.pop()!;
      if (left.children.length) c.children.unshift(left.children.pop()!);
    } else if (right && right.keys.length > min) {
      events.push("borrow");
      c.keys.push(n.keys[i]);
      n.keys[i] = right.keys.shift()!;
      if (right.children.length) c.children.push(right.children.shift()!);
    } else if (left) {
      events.push("merge");
      left.keys.push(n.keys[i - 1], ...c.keys);
      left.children.push(...c.children);
      n.keys.splice(i - 1, 1);
      n.children.splice(i, 1);
    } else if (right) {
      events.push("merge");
      c.keys.push(n.keys[i], ...right.keys);
      c.children.push(...right.children);
      n.keys.splice(i, 1);
      n.children.splice(i + 1, 1);
    }
  }
  function removeB(n: BNode, k: number) {
    let i = 0;
    while (i < n.keys.length && n.keys[i] < k) i++;
    if (n.keys[i] === k) {
      if (!n.children.length) n.keys.splice(i, 1);
      else {
        let before = n.children[i];
        while (before.children.length) before = before.children.at(-1)!;
        const predecessor = before.keys.at(-1)!;
        n.keys[i] = predecessor;
        removeB(n.children[i], predecessor);
        repair(n, i);
      }
    } else if (n.children.length) {
      removeB(n.children[i], k);
      repair(n, i);
    }
  }
  function apply(op: Params["operations"][number]) {
    if (p.kind === "bst" || p.kind === "avl")
      binaryRoot = change(
        binaryRoot,
        op.key,
        op.type === "insert",
        p.kind === "avl",
        events
      );
    else if (p.kind === "heap") {
      const i = heap.indexOf(op.key);
      if (op.type === "insert") {
        if (i < 0) {
          heap.push(op.key);
          up(heap, heap.length - 1, events);
        }
      } else if (i >= 0) {
        const last = heap.pop()!;
        if (i < heap.length) {
          heap[i] = last;
          up(heap, i, events);
          down(heap, heap.indexOf(last), events);
        }
      }
    } else {
      if (op.type === "insert") {
        insertB(bRoot, op.key);
        if (bRoot.keys.length >= p.order) {
          const root = node([], [bRoot]);
          split(root, 0);
          bRoot = root;
        }
      } else {
        removeB(bRoot, op.key);
        if (!bRoot.keys.length && bRoot.children.length)
          bRoot = bRoot.children[0];
      }
    }
  }
  for (const key of p.keys) apply({ type: "insert", key });
  const snapshot = () =>
    p.kind === "heap"
      ? heapTree(heap)
      : p.kind === "btree"
        ? bRoot.keys.length
          ? bSnapshot(bRoot)
          : null
        : toTree(binaryRoot);
  const frames: TreeFrame[] = [];
  const emit = (
    root: TreeNode | null,
    captionKey: string,
    op?: Params["operations"][number],
    active?: string
  ) => {
    const layout = root
      ? tree<TreeNode>().size([480, 210])(hierarchy(root))
      : null;
    frames.push({
      root,
      positions: layout
        ? layout.descendants().map((n) => ({
            id: n.data.id,
            x: n.x + 20,
            y: n.y + 45,
            parent: n.parent?.data.id,
          }))
        : [],
      captionKey,
      captionVars: { key: op?.key ?? "", kind: p.kind },
      operation: op,
      active,
    });
  };
  emit(snapshot(), "tree-ops.initial");
  for (const [index, op] of p.operations.entries()) {
    const before = snapshot();
    let cursor = before;
    while (cursor) {
      emit(before, "tree-ops.compare", op, cursor.id);
      if (cursor.keys.includes(op.key)) break;
      const i = cursor.keys.findIndex((k) => op.key < k);
      cursor =
        p.kind === "bst" || p.kind === "avl"
          ? (cursor.children.find((c) =>
              op.key < cursor!.keys[0]
                ? c.keys[0] < cursor!.keys[0]
                : c.keys[0] > cursor!.keys[0]
            ) ?? null)
          : p.kind === "heap"
            ? null
            : (cursor.children[i < 0 ? cursor.children.length - 1 : i] ?? null);
    }
    events = [];
    apply(op);
    const after = snapshot();
    // Explain balancing steps on the pre-operation snapshot, then publish the
    // fully valid result atomically. No invalid intermediate tree is exposed.
    for (const event of events) emit(before, `tree-ops.${event}`, op);
    emit(
      before,
      op.type === "insert" ? "tree-ops.insert" : "tree-ops.delete",
      op
    );
    frames.at(-1)!.question = binary(
      `tree-${index}`,
      "tree-ops.question",
      JSON.stringify(before?.keys ?? []) !== JSON.stringify(after?.keys ?? [])
    );
    emit(after, "tree-ops.result", op);
  }
  return finish(frames, p.predictQuestions);
}
