import type { TreeNode, TreeModel, Trace } from "./model";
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

export function createHeap(trace: Trace): TreeModel {
  const heap: number[] = [];
  function up(start: number) {
    let i = start;
    while (i > 0) {
      const parent = Math.floor((i - 1) / 2);
      trace.compare([`key-${heap[parent]}`, `key-${heap[i]}`]);
      if (heap[parent] <= heap[i]) break;
      trace.mutate("sift-up", [`key-${heap[parent]}`, `key-${heap[i]}`], () => {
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
      trace.compare([`key-${heap[i]}`, `key-${heap[c]}`]);
      if (heap[i] <= heap[c]) break;
      trace.mutate("sift-down", [`key-${heap[i]}`, `key-${heap[c]}`], () => {
        [heap[i], heap[c]] = [heap[c], heap[i]];
      });
      i = c;
    }
  }
  return {
    snapshot: () => heapTree(heap),
    apply(op) {
      const i = heap.indexOf(op.key);
      if (op.type === "insert" && i < 0) {
        trace.mutate("insert", [`key-${op.key}`], () => {
          heap.push(op.key);
        });
        up(heap.length - 1);
      } else if (op.type === "delete" && i >= 0) {
        let moved: number | undefined;
        trace.mutate("delete", [`key-${op.key}`, `key-${heap.at(-1)}`], () => {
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
    },
  };
}
