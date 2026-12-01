import { t } from "../../core/labels";
import type { SceneProps } from "../../core/types";
import type { Params } from "./schema";
import type { StateFrame } from "./frames";
import styles from "../shared/Scene.module.css";
export function Scene({
  frame,
  params,
  labels,
}: SceneProps<Params, StateFrame>) {
  const positions = params.states.map((s, i) => ({
    ...s,
    x:
      params.layout === "circle"
        ? 250 + 175 * Math.cos((i * 2 * Math.PI) / params.states.length)
        : 80 + (i % 3) * 170,
    y:
      params.layout === "circle"
        ? 190 + 130 * Math.sin((i * 2 * Math.PI) / params.states.length)
        : 60 + Math.floor(i / 3) * 90,
  }));
  const byId = new Map(positions.map((n) => [n.id, n]));
  return (
    <svg
      viewBox="0 0 500 390"
      className={styles.scene}
      role="img"
      aria-label={t(labels, frame.captionKey, frame.captionVars)}
    >
      {params.transitions.map((e, i) => {
        const a = byId.get(e.from)!,
          b = byId.get(e.to)!;
        const loop = a.id === b.id;
        const bend = 25 + (i % 3) * 14;
        const d = loop
          ? `M${a.x - 12},${a.y - 15} C${a.x - 65},${a.y - 80} ${a.x + 65},${a.y - 80} ${a.x + 12},${a.y - 15}`
          : `M${a.x},${a.y} Q${(a.x + b.x) / 2 + bend},${(a.y + b.y) / 2 - bend} ${b.x},${b.y}`;
        return (
          <g key={i}>
            <path
              d={d}
              className={
                frame.transition === i ? styles.highlight : styles.edge
              }
            />
            <text
              className={styles.label}
              x={loop ? a.x : (a.x + b.x) / 2 + bend / 2}
              y={loop ? a.y - 55 : (a.y + b.y) / 2 - bend / 2}
            >
              {e.event} →
            </text>
          </g>
        );
      })}
      {positions.map((n) => (
        <g key={n.id}>
          <circle
            cx={n.x}
            cy={n.y}
            r={25}
            className={`${styles.node} ${n.id === frame.current ? styles.active : ""} ${frame.error && n.id === frame.current ? styles.danger : ""}`}
          />
          <text x={n.x} y={n.y} className={styles.label}>
            {n.id}
          </text>
          <text x={n.x} y={n.y + 40} className={styles.label}>
            {n.label}
          </text>
        </g>
      ))}
    </svg>
  );
}
