interface LabelNode {
  id: string;
  label: string;
  x: number;
  y: number;
}
interface Box {
  left: number;
  right: number;
  top: number;
  bottom: number;
}
/** Conservative Latin one-em-per-character bounds; other scripts use HTML. Long text
 * is wrapped rather than squeezed into an unreadable SVG font or silently truncated. */
export function needsLabelKey(nodes: readonly LabelNode[]): boolean {
  const boxes: Box[] = [];
  for (const node of nodes) {
    const idWidth = Array.from(node.id).length * 15;
    if (idWidth > 36 || /[^\x20-\x7e]/.test(node.id + node.label)) return true;
    for (const [text, y] of [
      [node.id, node.y],
      [node.label, node.y + 38],
    ] as const) {
      const halfWidth = (Array.from(text).length * 15) / 2;
      const box = {
        left: node.x - halfWidth,
        right: node.x + halfWidth,
        top: y - 9,
        bottom: y + 9,
      };
      if (box.left < 8 || box.right > 492) return true;
      if (
        boxes.some(
          (other) =>
            Math.min(box.right, other.right) > Math.max(box.left, other.left) &&
            Math.min(box.bottom, other.bottom) > Math.max(box.top, other.top)
        )
      )
        return true;
      boxes.push(box);
    }
  }
  return false;
}
