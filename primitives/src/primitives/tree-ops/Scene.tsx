import { t } from "../../core/labels";
import type { SceneProps } from "../../core/types";
import type { Params } from "./schema";
import type { TreeFrame, TreeNode } from "./frames";
import styles from "../shared/Scene.module.css";
export function Scene({ frame, labels }: SceneProps<Params, TreeFrame>) {
  const nodes: TreeNode[] = [];
  function visit(n: TreeNode | null) {
    if (n) {
      nodes.push(n);
      n.children.forEach(visit);
    }
  }
  visit(frame.root);
  const positions = new Map(frame.positions.map((n) => [n.id, n]));
  return (
    <svg
      viewBox="0 0 520 310"
      className={styles.scene}
      role="img"
      aria-label={t(labels, frame.captionKey, frame.captionVars)}
    >
      {frame.positions
        .filter((n) => n.parent)
        .map((n) => {
          const a = positions.get(n.parent!)!;
          return (
            <path
              key={n.id}
              d={`M${a.x} ${a.y}L${n.x} ${n.y}`}
              className={styles.edge}
            />
          );
        })}
      {nodes.map((n) => {
        const a = positions.get(n.id)!;
        const w = Math.max(38, n.keys.length * 30);
        return (
          <g
            key={n.id}
            className={styles.node}
            style={{ transform: `translate(${a.x}px,${a.y}px)` }}
          >
            <rect
              x={-w / 2}
              y={-18}
              width={w}
              height={36}
              rx={6}
              className={`${styles.node} ${n.id === frame.active ? styles.active : ""}`}
            />
            <text x={0} y={0} className={styles.label}>
              {n.keys.join(" · ")}
            </text>
          </g>
        );
      })}
      {!frame.root && (
        <text x={260} y={150} className={styles.label}>
          {t(labels, "tree-ops.empty")}
        </text>
      )}
    </svg>
  );
}
