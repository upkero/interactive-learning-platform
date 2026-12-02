import { hierarchy, tree } from "d3-hierarchy";
import type { Frame } from "../../core/types";
import { assertConstraints } from "../../core/constraints";
import { binary, finish } from "../shared/model";
import { paramsSchema, constraints, type Params } from "./schema";
interface BinaryNode {
  key: number;
  left: BinaryNode | null;
  right: BinaryNode | null;
}
interface Link {
  get: () => BinaryNode | null;
  set: (node: BinaryNode | null) => void;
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
  width: number;
  height: number;
  focus: string[];
  phase: "initial" | "compare" | "before" | "after" | "result";
  /** Intermediate snapshots can be unbalanced or under/overfull. All remain
   * connected, ordered structures; full invariants hold at operation boundaries. */
  settled: boolean;
  operation?: Params["operations"][number];
  operationIndex?: number;
}
const height = (n: BinaryNode | null): number =>
  n ? 1 + Math.max(height(n.left), height(n.right)) : 0;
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
  return i < a.length
    ? {
        id: `key-${a[i]}`,
        keys: [a[i]],
        children: [heapTree(a, i * 2 + 1), heapTree(a, i * 2 + 2)].filter(
          (v): v is TreeNode => v !== null
        ),
      }
    : null;
}
function bSnapshot(n: BNode): TreeNode {
  return { id: n.id, keys: [...n.keys], children: n.children.map(bSnapshot) };
}
export function buildFrames(input: Params): TreeFrame[] {
  const p = paramsSchema.parse(input);
  assertConstraints(p, constraints);
  let binaryRoot: BinaryNode | null = null;
  const rootLink: Link = {
    get: () => binaryRoot,
    set: (n) => {
      binaryRoot = n;
    },
  };
  const childLink = (n: BinaryNode, side: "left" | "right"): Link => ({
    get: () => n[side],
    set: (v) => {
      n[side] = v;
    },
  });
  const heap: number[] = [];
  let nextId = 0;
  const node = (keys: number[] = [], children: BNode[] = []): BNode => ({
    id: `b-${nextId++}`,
    keys,
    children,
  });
  let bRoot = node();
  const min = Math.ceil(p.order / 2) - 1;
  let recording = false;
  let operation: Params["operations"][number] | undefined;
  let operationIndex: number | undefined;
  const frames: TreeFrame[] = [];
  const snapshot = () =>
    p.kind === "heap"
      ? heapTree(heap)
      : p.kind === "btree"
        ? bRoot.keys.length || bRoot.children.length
          ? bSnapshot(bRoot)
          : null
        : toTree(binaryRoot);
  function emit(
    action: string,
    phase: TreeFrame["phase"],
    focus: string[] = []
  ) {
    if (!recording) return undefined;
    const root = snapshot(),
      h = root ? hierarchy(root) : null;
    const gap = h
      ? Math.max(
          ...h.descendants().map((n) => Math.max(38, n.data.keys.length * 30))
        ) + 24
      : 62;
    const layout = h ? tree<TreeNode>().nodeSize([gap, 64])(h) : null,
      nodes = layout?.descendants() ?? [];
    const lo = Math.min(0, ...nodes.map((n) => n.x)),
      hi = Math.max(0, ...nodes.map((n) => n.x));
    const width = Math.max(520, hi - lo + gap + 40),
      offset = (width - hi - lo) / 2;
    const frame: TreeFrame = {
      root,
      positions: nodes.map((n) => ({
        id: n.data.id,
        x: n.x + offset,
        y: n.y + 45,
        parent: n.parent?.data.id,
      })),
      width,
      height: Math.max(310, (layout?.height ?? 0) * 64 + 130),
      focus,
      phase,
      settled: phase === "initial" || phase === "result",
      captionKey: `tree-ops.${action}`,
      captionVars: { key: operation?.key ?? "", kind: p.kind },
      operation,
      operationIndex,
    };
    frames.push(frame);
    return frame;
  }
  function mutate(action: string, focus: string[], change: () => void) {
    const before = emit(action, "before", focus);
    change();
    const after = emit(action, "after", focus);
    if (before && after)
      before.question = binary(
        `tree-${frames.length}`,
        "tree-ops.question",
        JSON.stringify(before.root?.keys ?? []) !==
          JSON.stringify(after.root?.keys ?? [])
      );
  }
  function rotate(ref: Link, direction: "left" | "right") {
    const n = ref.get()!,
      promoted = direction === "left" ? n.right! : n.left!;
    mutate(
      `rotate-${direction}`,
      [`key-${n.key}`, `key-${promoted.key}`],
      () => {
        if (direction === "left") {
          n.right = promoted.left;
          promoted.left = n;
        } else {
          n.left = promoted.right;
          promoted.right = n;
        }
        // Reattach before recording, including a changed global or subtree root.
        ref.set(promoted);
      }
    );
  }
  function balance(ref: Link) {
    if (p.kind !== "avl") return;
    const n = ref.get();
    if (!n) return;
    const delta = height(n.left) - height(n.right);
    if (delta > 1) {
      if (height(n.left!.left) < height(n.left!.right))
        rotate(childLink(n, "left"), "left");
      rotate(ref, "right");
    } else if (delta < -1) {
      if (height(n.right!.right) < height(n.right!.left))
        rotate(childLink(n, "right"), "right");
      rotate(ref, "left");
    }
  }
  function changeBinary(ref: Link, k: number, insert: boolean): void {
    const n = ref.get();
    if (!n) {
      if (insert)
        mutate("insert", [`key-${k}`], () =>
          ref.set({ key: k, left: null, right: null })
        );
      return;
    }
    emit("compare", "compare", [`key-${n.key}`]);
    if (k < n.key) changeBinary(childLink(n, "left"), k, insert);
    else if (k > n.key) changeBinary(childLink(n, "right"), k, insert);
    else if (!insert) {
      if (!n.left || !n.right)
        mutate("delete", [`key-${k}`], () => ref.set(n.left ?? n.right));
      else {
        const path: Link[] = [childLink(n, "right")];
        while (path.at(-1)!.get()!.left)
          path.push(childLink(path.at(-1)!.get()!, "left"));
        const successor = path.at(-1)!.get()!;
        mutate("replace", [`key-${k}`, `key-${successor.key}`], () => {
          path.at(-1)!.set(successor.right);
          n.key = successor.key;
        });
        for (const link of path.reverse()) balance(link);
      }
    }
    balance(ref);
  }
  function up(start: number) {
    let i = start;
    while (i > 0) {
      const parent = Math.floor((i - 1) / 2);
      emit("compare", "compare", [`key-${heap[parent]}`, `key-${heap[i]}`]);
      if (heap[parent] <= heap[i]) break;
      mutate("sift-up", [`key-${heap[parent]}`, `key-${heap[i]}`], () => {
        [heap[i], heap[parent]] = [heap[parent], heap[i]];
      });
      i = parent;
    }
  }
  function down(start: number) {
    let i = start;
    while (i * 2 + 1 < heap.length) {
      let c = i * 2 + 1;
      if (c + 1 < heap.length && heap[c + 1] < heap[c]) c++;
      emit("compare", "compare", [`key-${heap[i]}`, `key-${heap[c]}`]);
      if (heap[i] <= heap[c]) break;
      mutate("sift-down", [`key-${heap[i]}`, `key-${heap[c]}`], () => {
        [heap[i], heap[c]] = [heap[c], heap[i]];
      });
      i = c;
    }
  }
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
    emit("compare", "compare", [n.id]);
    let i = 0;
    while (i < n.keys.length && n.keys[i] < k) i++;
    if (n.keys[i] === k) return;
    if (!n.children.length)
      mutate("insert", [n.id], () => {
        n.keys.splice(i, 0, k);
      });
    else {
      insertB(n.children[i], k);
      if (n.children[i].keys.length >= p.order)
        mutate("split", [n.id, n.children[i].id], () => splitRaw(n, i));
    }
  }
  function repair(n: BNode, i: number) {
    const c = n.children[i];
    if (c.keys.length >= min) return;
    const left = n.children[i - 1],
      right = n.children[i + 1];
    if (left && left.keys.length > min)
      mutate("borrow", [n.id, left.id, c.id], () => {
        c.keys.unshift(n.keys[i - 1]);
        n.keys[i - 1] = left.keys.pop()!;
        if (left.children.length) c.children.unshift(left.children.pop()!);
      });
    else if (right && right.keys.length > min)
      mutate("borrow", [n.id, right.id, c.id], () => {
        c.keys.push(n.keys[i]);
        n.keys[i] = right.keys.shift()!;
        if (right.children.length) c.children.push(right.children.shift()!);
      });
    else if (left)
      mutate("merge", [n.id, left.id, c.id], () => {
        left.keys.push(n.keys[i - 1], ...c.keys);
        left.children.push(...c.children);
        n.keys.splice(i - 1, 1);
        n.children.splice(i, 1);
      });
    else if (right)
      mutate("merge", [n.id, right.id, c.id], () => {
        c.keys.push(n.keys[i], ...right.keys);
        c.children.push(...right.children);
        n.keys.splice(i, 1);
        n.children.splice(i + 1, 1);
      });
  }
  function removeB(n: BNode, k: number) {
    emit("compare", "compare", [n.id]);
    let i = 0;
    while (i < n.keys.length && n.keys[i] < k) i++;
    if (n.keys[i] === k) {
      if (!n.children.length)
        mutate("delete", [n.id], () => {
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
        mutate("replace", [n.id, predecessor.id], () => {
          n.keys[i] = predecessor.keys.pop()!;
        });
        for (const { parent, index } of path.reverse()) repair(parent, index);
      }
    } else if (n.children.length) {
      removeB(n.children[i], k);
      repair(n, i);
    }
  }
  function apply(op: Params["operations"][number]) {
    if (p.kind === "bst" || p.kind === "avl")
      changeBinary(rootLink, op.key, op.type === "insert");
    else if (p.kind === "heap") {
      const i = heap.indexOf(op.key);
      if (op.type === "insert" && i < 0) {
        mutate("insert", [`key-${op.key}`], () => {
          heap.push(op.key);
        });
        up(heap.length - 1);
      } else if (op.type === "delete" && i >= 0) {
        let moved: number | undefined;
        mutate("delete", [`key-${op.key}`, `key-${heap.at(-1)}`], () => {
          const last = heap.pop()!;
          if (i < heap.length) {
            heap[i] = last;
            moved = last;
          }
        });
        if (moved !== undefined) {
          up(i);
          down(heap.indexOf(moved));
        }
      }
    } else if (op.type === "insert") {
      insertB(bRoot, op.key);
      if (bRoot.keys.length >= p.order)
        mutate("split", [bRoot.id], () => {
          bRoot = node([], [bRoot]);
          splitRaw(bRoot, 0);
        });
    } else {
      removeB(bRoot, op.key);
      if (!bRoot.keys.length && bRoot.children.length)
        mutate("collapse", [bRoot.id, bRoot.children[0].id], () => {
          bRoot = bRoot.children[0];
        });
    }
  }
  for (const key of p.keys) apply({ type: "insert", key });
  recording = true;
  emit("initial", "initial");
  for (const [index, op] of p.operations.entries()) {
    operation = op;
    operationIndex = index;
    apply(op);
    emit("result", "result");
  }
  return finish(frames, p.predictQuestions);
}
