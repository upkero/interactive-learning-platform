import { t } from "../../core/labels";
import type { SceneProps } from "../../core/types";
import type { Params } from "./schema";
import type { ArrayFrame } from "./frames";
import styles from "../shared/Scene.module.css";
export function Scene({ frame, labels }: SceneProps<Params, ArrayFrame>) {
  const columns = Math.min(4, frame.cells.length);
  const width = columns * 60 + 12;
  const rows = Math.ceil(frame.cells.length / columns);
  const search = frame.target !== undefined;
  const target = search
    ? t(labels, "array-ops.target", { target: frame.target! })
    : "";
  return (
    <svg
      className={`${styles.scene} ${styles.arrayScene}`}
      viewBox={`0 0 ${width} ${rows * 100 + (search ? 45 : 10)}`}
      role="img"
      aria-label={`${target} ${t(labels, frame.captionKey, frame.captionVars)} ${frame.cells.map((c) => c.value).join(", ")}`}
    >
      {search && (
        <text x={width / 2} y={17} className={styles.label}>
          {target}
        </text>
      )}
      {frame.cells.map((c, i) => (
        <g
          key={c.id}
          style={{
            transform: `translate(${10 + (i % columns) * 60}px, ${(search ? 50 : 20) + Math.floor(i / columns) * 100}px)`,
          }}
          className={styles.node}
        >
          <rect
            width={46}
            height={46}
            rx={4}
            className={`${styles.node} ${frame.active.includes(i) ? styles.active : ""} ${frame.done ? styles.done : ""}`}
          />
          <text x={23} y={24} className={styles.label}>
            {c.value}
          </text>
          <text x={23} y={65} className={styles.label}>
            {i}
          </text>
          {frame.range && i >= frame.range[0] && i <= frame.range[1] && (
            <path d="M0 80H46" className={styles.highlight} />
          )}
        </g>
      ))}
    </svg>
  );
}
