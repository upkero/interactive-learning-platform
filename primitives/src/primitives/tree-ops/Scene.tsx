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
      viewBox={`0 0 ${frame.width} ${frame.height}`}
      className={styles.scene}
      role="img"
      aria-label={`${t(labels, frame.captionKey, frame.captionVars)} ${t(labels, `tree-ops.phase.${frame.phase}`)}`}
      data-phase={frame.phase}
      data-action={frame.captionKey.slice("tree-ops.".length)}
      data-settled={String(frame.settled)}
    >
      {frame.positions
        .filter((n) => n.parent)
        .map((n) => {
          const a = positions.get(n.parent!)!;
          return (
            <path
              key={n.id}
              data-child-id={n.id}
              data-parent-id={n.parent}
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
            data-node-id={n.id}
            data-keys={n.keys.join(",")}
            className={styles.node}
            style={{ transform: `translate(${a.x}px,${a.y}px)` }}
          >
            <rect
              x={-w / 2}
              y={-18}
              width={w}
              height={36}
              rx={6}
              className={`${styles.node} ${frame.focus.includes(n.id) ? styles.active : ""}`}
            />
            <text x={0} y={0} className={styles.label}>
              {n.keys.length ? n.keys.join(" · ") : "∅"}
            </text>
          </g>
        );
      })}
      {!frame.root && (
        <text x={frame.width / 2} y={100} className={styles.label}>
          {t(labels, "tree-ops.empty")}
        </text>
      )}
      {!frame.settled && (
        <text
          x={frame.width / 2}
          y={frame.height - 42}
          className={styles.label}
        >
          {t(labels, "tree-ops.transient")}
        </text>
      )}
      <text x={frame.width / 2} y={frame.height - 18} className={styles.label}>
        {t(labels, `tree-ops.phase.${frame.phase}`)}
      </text>
    </svg>
  );
}
