import { t } from "../../core/labels";
import type { SceneProps } from "../../core/types";
import type { Params } from "./schema";
import type { TimelineFrame } from "./frames";
import styles from "../shared/Scene.module.css";
export function Scene({ frame, labels }: SceneProps<Params, TimelineFrame>) {
  const x = (n: number) => 70 + (410 * n) / Math.max(1, frame.end);
  return (
    <svg
      viewBox={`0 0 500 ${frame.lanes.length * 52 + 50}`}
      className={styles.scene}
      role="img"
      aria-label={t(labels, frame.captionKey, frame.captionVars)}
    >
      {frame.lanes.map((lane, i) => (
        <g key={lane}>
          <text x={30} y={i * 52 + 30} className={styles.label}>
            {lane}
          </text>
          <path d={`M70 ${i * 52 + 45} H480`} className={styles.edge} />
        </g>
      ))}
      {frame.intervals.map((v, i) => (
        <g key={i}>
          <rect
            x={x(v.start)}
            y={frame.lanes.indexOf(v.lane) * 52 + 12}
            width={x(v.end) - x(v.start)}
            height={30}
            className={`${styles.node} ${v.start <= frame.time && v.end > frame.time ? styles.active : ""} ${v.kind === "lock" ? styles.danger : ""}`}
          />
          <title>{`${v.lane}: ${v.start}–${v.end} ${v.kind}`}</title>
        </g>
      ))}
      <path
        d={`M${x(frame.time)} 0V${frame.lanes.length * 52 + 5}`}
        className={styles.highlight}
      />
      <text
        x={x(frame.time)}
        y={frame.lanes.length * 52 + 25}
        className={styles.label}
      >
        {frame.time}
      </text>
    </svg>
  );
}
