import { createBst } from "./bst";
import {
  childLink,
  type BinaryNode,
  type Link,
  type TreeModel,
  type Trace,
} from "./model";
const height = (n: BinaryNode | null): number =>
  n ? 1 + Math.max(height(n.left), height(n.right)) : 0;

export function createAvl(trace: Trace): TreeModel {
  function rotate(ref: Link, direction: "left" | "right") {
    const n = ref.get()!,
      promoted = direction === "left" ? n.right! : n.left!;
    trace.mutate(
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
  return createBst(trace, balance);
}
