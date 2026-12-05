import { scaleLinear, scaleLog } from "d3-scale";
import { t } from "../../core/labels";
import type { SceneProps } from "../../core/types";
import type { Params } from "./schema";
import { evaluate, type PlotFrame } from "./frames";
import styles from "../shared/Scene.module.css";
import labelStyles from "./Labels.module.css";
export function Scene({
  frame,
  params: p,
  labels,
}: SceneProps<Params, PlotFrame>) {
  const tickScale = (p.scale === "log" ? scaleLog() : scaleLinear())
    .domain([p.xMin, p.xMax])
    .range([60, 470]);
  // log1p preserves adjacent positive IEEE-754 endpoints even when log(a) === log(b).
  const span = p.xMax - p.xMin;
  const logSpan = Math.log1p(span / p.xMin);
  const x = (value: number) =>
    value === p.xMin
      ? 60
      : value === p.xMax
        ? 470
        : 60 +
          410 *
            (p.scale === "log"
              ? Math.log1p((value - p.xMin) / p.xMin) / logSpan
              : (value - p.xMin) / span);
  let tickValues = tickScale.ticks(4).filter((v) => v >= p.xMin && v <= p.xMax);
  tickValues = Array.from(new Set(tickValues));
  if (tickValues.length < 2) tickValues = [p.xMin, p.xMax];
  // Shortest round-trip decimal strings distinguish every distinct tick.
  const ticks: {
    value: number;
    label: string;
    anchor: "start" | "middle" | "end";
  }[] = [];
  let right = -Infinity;
  tickValues.forEach((value, i) => {
    const label = String(value);
    const anchor =
      i === 0 ? "start" : i === tickValues.length - 1 ? "end" : "middle";
    const width = label.length * 8;
    const left =
      x(value) -
      (anchor === "middle" ? width / 2 : anchor === "end" ? width : 0);
    if (left > right + 12) {
      ticks.push({ value, label, anchor });
      right = left + width;
    }
  });
  const max = Math.max(...p.curves.map((c) => evaluate(c, p.xMax)));
  const y = scaleLinear().domain([0, max]).nice().range([240, 30]);
  const colors = [styles.curve0, styles.curve1, styles.curve2, styles.curve3];
  // One em per code point is a conservative bound for supported fonts.
  // Keep the compact SVG layout for normal labels; full boundary strings wrap
  // in HTML, where clipping is not hidden by SVG's scrollWidth behavior.
  const width = (label: string) => Array.from(label).length * 15;
  // Leave room for a numbered marker in SVG space, at every viewport size.
  const markerGap = 20;
  const pointGroups: {
    left: number;
    right: number;
    points: Params["points"];
  }[] = [];
  let previousLabelRight = -Infinity;
  let labelsOverlap = false;
  for (const point of [...p.points].sort((a, b) => a.x - b.x)) {
    const position = x(point.x);
    const halfWidth = width(point.label) / 2;
    labelsOverlap ||= position - halfWidth < previousLabelRight + 4;
    previousLabelRight = Math.max(previousLabelRight, position + halfWidth);

    const previous = pointGroups.at(-1);
    if (previous && position - previous.right < markerGap) {
      previous.right = position;
      previous.points.push(point);
    } else {
      pointGroups.push({ left: position, right: position, points: [point] });
    }
  }
  const useLabelKey =
    labelsOverlap ||
    pointGroups.length !== p.points.length ||
    p.curves.some((c) => width(`${c.id}: ${c.label}`) > 410) ||
    p.points.some(
      (v) =>
        x(v.x) - width(v.label) / 2 < 10 || x(v.x) + width(v.label) / 2 > 490
    );
  return (
    <>
      <svg
        viewBox="0 0 500 360"
        className={styles.scene}
        role="img"
        data-x={frame.x}
        aria-label={t(labels, frame.captionKey, frame.captionVars)}
      >
        <path d="M60 30V240H470" className={styles.edge} />
        {ticks.map(({ value, label, anchor }) => (
          <text
            data-axis="x"
            data-value={value}
            key={value}
            x={x(value)}
            y={260}
            className={styles.label}
            style={{ textAnchor: anchor }}
          >
            {label}
          </text>
        ))}
        {y.ticks(3).map((v) => (
          <text key={v} x={27} y={y(v)} className={styles.label}>
            {y.tickFormat(3)(v)}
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
              {!useLabelKey && (
                <text x={60} y={285 + i * 20} className={styles.legend}>
                  {c.id}: {c.label}
                </text>
              )}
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
        {pointGroups.map(({ left, right, points }, i) => (
          <g key={points[0].x}>
            <path
              d={
                left === right
                  ? `M${left} 30V240`
                  : `M${left} 30H${right}V240H${left}Z`
              }
              className={styles.edge}
              data-point-guide
            />
            <text
              x={(left + right) / 2}
              y={15}
              className={styles.label}
              data-point-marker
            >
              {useLabelKey ? i + 1 : points[0].label}
            </text>
          </g>
        ))}
      </svg>
      {useLabelKey && (
        <>
          <dl
            className={labelStyles.key}
            aria-label={t(labels, "param-plot.legend")}
          >
            {p.curves.map((c, i) => (
              <div key={c.id} data-curve-details className={labelStyles.entry}>
                <dt className={labelStyles.identifier}>
                  <svg width="32" height="16" aria-hidden="true">
                    <path
                      d="M0 8H28"
                      className={`${styles.edge} ${colors[i]}`}
                    />
                  </svg>
                  <span data-full-curve-id>{c.id}</span>
                </dt>
                <dd data-full-curve-label className={labelStyles.name}>
                  {c.label}
                </dd>
              </div>
            ))}
          </dl>
          {p.points.length > 0 && (
            <ol
              className={labelStyles.points}
              aria-label={t(labels, "param-plot.points")}
            >
              {pointGroups.map(({ left, right, points }) => (
                <li key={points[0].x} className={labelStyles.entry}>
                  {points.map((point, i) => (
                    <span key={i}>
                      {i > 0 && ", "}
                      <span data-full-point-label>{point.label}</span>
                      {left !== right && ` (x = ${point.x})`}
                    </span>
                  ))}
                  {left === right && ` (x = ${points[0].x})`}
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </>
  );
}
