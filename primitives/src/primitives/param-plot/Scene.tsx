import { scaleLinear, scaleLog } from "d3-scale";
import { t } from "../../core/labels";
import type { SceneProps } from "../../core/types";
import type { Params } from "./schema";
import { evaluate, type PlotFrame } from "./frames";
import styles from "../shared/Scene.module.css";
export function Scene({
  frame,
  params: p,
  labels,
}: SceneProps<Params, PlotFrame>) {
  const x = (p.scale === "log" ? scaleLog() : scaleLinear())
    .domain([p.xMin, p.xMax])
    .range([60, 470]);
  const max = Math.max(...p.curves.map((c) => evaluate(c, p.xMax)));
  const y = scaleLinear().domain([0, max]).nice().range([240, 30]);
  const colors = [styles.curve0, styles.curve1, styles.curve2, styles.curve3];
  return (
    <svg
      viewBox="0 0 500 360"
      className={styles.scene}
      role="img"
      data-x={frame.x}
      aria-label={t(labels, frame.captionKey, frame.captionVars)}
    >
      <path d="M60 30V240H470" className={styles.edge} />
      {x
        .ticks(4)
        .filter((v) => v >= p.xMin && v <= p.xMax)
        .map((v) => (
          <text key={v} x={x(v)} y={260} className={styles.label}>
            {Number(v.toPrecision(2))}
          </text>
        ))}
      {y.ticks(3).map((v) => (
        <text key={v} x={27} y={y(v)} className={styles.label}>
          {Number(v.toPrecision(2))}
        </text>
      ))}
      {p.curves.map((c, i) => {
        const points = Array.from({ length: 101 }, (_, j) => {
          const n = p.xMin + ((frame.x - p.xMin) * j) / 100;
          return `${j ? "L" : "M"}${x(n)},${y(evaluate(c, n))}`;
        }).join(" ");
        return (
          <g key={c.id}>
            <path d={points} className={`${styles.edge} ${colors[i]}`} />
            <text x={60} y={285 + i * 20} className={styles.legend}>
              {c.id}: {c.label}
            </text>
            <circle
              data-curve-id={c.id}
              cx={x(frame.x)}
              cy={y(evaluate(c, frame.x))}
              r={4 + i}
              className={`${styles.node} ${colors[i]}`}
            />
          </g>
        );
      })}
      {p.points.map((v, i) => (
        <g key={i}>
          <path d={`M${x(v.x)} 30V240`} className={styles.edge} />
          <text x={x(v.x)} y={15} className={styles.label}>
            {v.label}
          </text>
        </g>
      ))}
    </svg>
  );
}
