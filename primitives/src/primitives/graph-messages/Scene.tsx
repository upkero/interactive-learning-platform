import { t } from "../../core/labels";
import type { SceneProps } from "../../core/types";
import type { Params } from "./schema";
import type { GraphFrame } from "./frames";
import styles from "../shared/Scene.module.css";
export function Scene({
  frame,
  params,
  labels,
}: SceneProps<Params, GraphFrame>) {
  const byId = new Map(frame.nodes.map((n) => [n.id, n]));
  const m = frame.message,
    a = m ? byId.get(m.from)! : null,
    b = m ? byId.get(m.to)! : null;
  return (
    <svg
      viewBox="0 0 500 320"
      className={styles.scene}
      role="img"
      data-stage={frame.stage}
      aria-label={t(labels, frame.captionKey, frame.captionVars)}
    >
      {params.edges.map((e, i) => {
        const x = byId.get(e.from)!,
          y = byId.get(e.to)!;
        return (
          <line
            key={i}
            x1={x.x}
            y1={x.y}
            x2={y.x}
            y2={y.y}
            className={`${styles.edge} ${m?.channelState === "blocked" && ((e.from === m.from && e.to === m.to) || (e.from === m.to && e.to === m.from)) ? styles.danger : ""}`}
          />
        );
      })}
      {a && b && (
        <g>
          <line
            x1={a.x}
            y1={a.y}
            x2={b.x}
            y2={b.y}
            className={`${styles.highlight} ${frame.stage === "lost" ? styles.danger : ""}`}
          />
          <text
            x={(a.x + b.x) / 2}
            y={(a.y + b.y) / 2 - 18}
            className={styles.label}
          >
            {m!.label} {frame.stage === "lost" ? "×" : "→"}
          </text>
          <circle
            r={7}
            className={`${styles.node} ${styles.active} ${frame.stage === "lost" ? styles.danger : ""}`}
            style={{
              transform: `translate(${frame.stage === "delivered" ? b.x : (a.x + b.x) / 2}px, ${frame.stage === "delivered" ? b.y : (a.y + b.y) / 2}px)`,
            }}
          />
        </g>
      )}
      {frame.nodes.map((n) => (
        <g key={n.id}>
          <circle
            cx={n.x}
            cy={n.y}
            r={22}
            className={`${styles.node} ${m?.to === n.id ? styles.active : ""}`}
          />
          <text x={n.x} y={n.y + 38} className={styles.label}>
            {n.label}
          </text>
          <text x={n.x} y={n.y} className={styles.label}>
            {n.id}
          </text>
        </g>
      ))}
    </svg>
  );
}
