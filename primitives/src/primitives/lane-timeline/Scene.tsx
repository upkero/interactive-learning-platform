import { useId } from "react";
import { t } from "../../core/labels";
import type { SceneProps } from "../../core/types";
import type { Params } from "./schema";
import type { TimelineFrame } from "./frames";
import styles from "../shared/Scene.module.css";
import keyStyles from "../shared/LabelKey.module.css";
export function Scene({
  frame,
  labels,
  mode,
  params,
}: SceneProps<Params, TimelineFrame>) {
  const schedule =
    mode === "predict" && params.variant === "schedule" ? params : undefined;
  const intervals = schedule
    ? frame.intervals.filter((interval) => interval.start <= frame.time)
    : frame.intervals;
  const x = (n: number) => 70 + (410 * n) / Math.max(1, frame.end);
  const id = useId().replaceAll(":", "");
  const fill = (kind: string) =>
    kind === "run" ? "var(--g-viz-muted)" : `url(#${id}-${kind})`;
  return (
    <>
      <svg
        viewBox={`0 0 500 ${frame.lanes.length * 52 + 95}`}
        className={styles.scene}
        role="img"
        aria-label={t(labels, frame.captionKey, frame.captionVars)}
      >
        <defs>
          <pattern
            id={`${id}-wait`}
            width={8}
            height={8}
            patternUnits="userSpaceOnUse"
          >
            <path d="M-2 2L2 -2M0 8L8 0M6 10L10 6" className={styles.edge} />
          </pattern>
          <pattern
            id={`${id}-lock`}
            width={8}
            height={8}
            patternUnits="userSpaceOnUse"
          >
            <path d="M0 0L8 8M0 8L8 0" className={styles.danger} />
          </pattern>
        </defs>
        {frame.lanes.map((lane, i) => (
          <g key={lane}>
            <text x={30} y={i * 52 + 30} className={styles.label}>
              {i + 1}
            </text>
            <path d={`M70 ${i * 52 + 45} H480`} className={styles.edge} />
          </g>
        ))}
        {intervals.map((v, i) => (
          <g key={i}>
            <rect
              x={x(v.start)}
              y={frame.lanes.indexOf(v.lane) * 52 + 12}
              width={x(v.end) - x(v.start)}
              height={30}
              data-kind={v.kind}
              style={{ fill: fill(v.kind) }}
              className={`${styles.node} ${v.start <= frame.time && v.end > frame.time ? styles.active : ""} ${v.kind === "wait" ? styles.wait : ""} ${v.kind === "lock" ? styles.danger : ""}`}
            />
            <title>{`${v.lane}: ${v.start}–${v.end} ${t(labels, `lane-timeline.${v.kind}`)}`}</title>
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
        {(["run", "wait", "lock"] as const).map((kind, i) => (
          <g
            key={kind}
            transform={`translate(${20 + i * 155},${frame.lanes.length * 52 + 60})`}
          >
            <rect
              width={18}
              height={18}
              style={{ fill: fill(kind) }}
              className={`${styles.node} ${kind === "wait" ? styles.wait : kind === "lock" ? styles.danger : ""}`}
            />
            <text x={82} y={9} className={styles.label}>
              {t(labels, `lane-timeline.${kind}`)}
            </text>
          </g>
        ))}
      </svg>
      {schedule && (
        <p className={keyStyles.message} data-scheduling-policy>
          {t(labels, `lane-timeline.policy.${schedule.algorithm}`, {
            quantum: schedule.quantum,
          })}
        </p>
      )}
      <dl className={keyStyles.key}>
        {frame.lanes.map((lane, i) => {
          const process = schedule?.processes[i];
          return (
            <div className={keyStyles.entry} key={lane}>
              <dt className={keyStyles.identifier} data-lane-name>
                {i + 1}. <bdi>{lane}</bdi>
              </dt>
              {process && (
                <dd className={keyStyles.name} data-process-input>
                  {t(labels, "lane-timeline.processInput", {
                    arrival: process.arrival,
                    duration: process.duration,
                  })}
                </dd>
              )}
            </div>
          );
        })}
      </dl>
    </>
  );
}
