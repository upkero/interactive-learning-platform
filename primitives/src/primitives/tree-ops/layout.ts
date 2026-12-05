import { hierarchy, tree } from "d3-hierarchy";
import type { TreeFrame, TreeNode } from "./model";
export function layout(
  root: TreeNode | null
): Pick<TreeFrame, "positions" | "width" | "height"> {
  const h = root ? hierarchy(root) : null;
  const gap = h
    ? Math.max(
        ...h.descendants().map((n) => Math.max(38, n.data.keys.length * 30))
      ) + 24
    : 62;
  const placed = h ? tree<TreeNode>().nodeSize([gap, 64])(h) : null,
    nodes = placed?.descendants() ?? [];
  const lo = Math.min(0, ...nodes.map((n) => n.x)),
    hi = Math.max(0, ...nodes.map((n) => n.x));
  const width = Math.max(520, hi - lo + gap + 40),
    offset = (width - hi - lo) / 2;
  return {
    positions: nodes.map((n) => ({
      id: n.data.id,
      x: n.x + offset,
      y: n.y + 45,
      parent: n.parent?.data.id,
    })),
    width,
    height: Math.max(310, (placed?.height ?? 0) * 64 + 130),
  };
}
