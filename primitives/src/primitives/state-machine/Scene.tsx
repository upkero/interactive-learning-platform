import { useId } from "react";
import { t } from "../../core/labels";
import type { SceneProps } from "../../core/types";
import type { Params } from "./schema";
import type { StateFrame } from "./frames";
import styles from "../shared/Scene.module.css";
import keyStyles from "../shared/LabelKey.module.css";

const radius = 25;

function edgePath(a: { x: number; y: number }, b: { x: number; y: number }) {
  if (a === b) {
    const inset = (radius + 2) / Math.SQRT2;
    return `M${a.x - inset},${a.y - inset} C${a.x - 60},${a.y - 78} ${a.x + 60},${a.y - 78} ${a.x + inset},${a.y - inset}`;
  }
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const distance = Math.hypot(dx, dy);
  const bend = Math.max(30, distance / 5);
  const control = {
    x: (a.x + b.x) / 2 - (dy / distance) * bend,
    y: (a.y + b.y) / 2 + (dx / distance) * bend,
  };
  const tip = (node: typeof a) => {
    const length = Math.hypot(control.x - node.x, control.y - node.y);
    const inset = (radius + 2) / length;
    return `${node.x + (control.x - node.x) * inset},${node.y + (control.y - node.y) * inset}`;
  };
  return `M${tip(a)} Q${control.x},${control.y} ${tip(b)}`;
}
export function Scene({
  frame,
  params,
  labels,
}: SceneProps<Params, StateFrame>) {
  const arrowId = useId();
  const positions = params.states.map((s, i) => ({
    ...s,
    number: i + 1,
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
  const edges = new Map<
    string,
    { from: string; to: string; events: string[]; active: boolean }
  >();
  params.transitions.forEach(({ from, to, event }, index) => {
    const key = JSON.stringify([from, to]);
    const edge = edges.get(key) ?? { from, to, events: [], active: false };
    edge.events.push(event);
    edge.active ||= frame.transition === index;
    edges.set(key, edge);
  });
  return (
    <>
      <svg
        viewBox="0 -22 500 412"
        className={styles.scene}
        role="img"
        aria-label={t(labels, frame.captionKey, frame.captionVars)}
      >
        <defs>
          {[false, true].map((active) => (
            <marker
              key={String(active)}
              id={`${arrowId}-${active}`}
              viewBox="0 0 10 10"
              refX="10"
              refY="5"
              markerWidth="10"
              markerHeight="10"
              markerUnits="userSpaceOnUse"
              orient="auto"
            >
              <path
                d="M0 0L10 5L0 10Z"
                fill={active ? "var(--g-viz-active)" : "var(--g-color-text)"}
              />
            </marker>
          ))}
        </defs>
        {Array.from(edges, ([key, edge]) => (
          <path
            key={key}
            data-state-edge
            data-from={edge.from}
            data-to={edge.to}
            d={edgePath(byId.get(edge.from)!, byId.get(edge.to)!)}
            markerEnd={`url(#${arrowId}-${edge.active})`}
            className={edge.active ? styles.highlight : styles.edge}
          >
            <title>{edge.events.join(", ")}</title>
          </path>
        ))}
        {positions.map((n) => (
          <g key={n.id}>
            <circle
              data-state={n.id}
              cx={n.x}
              cy={n.y}
              r={radius}
              className={`${styles.node} ${n.id === frame.current ? styles.active : ""} ${frame.error && n.id === frame.current ? styles.danger : ""}`}
            />
            <text x={n.x} y={n.y} className={styles.label}>
              {n.number}
            </text>
          </g>
        ))}
      </svg>
      <dl
        className={keyStyles.key}
        aria-label={t(labels, "state-machine.states")}
      >
        {positions.map((n) => (
          <div className={keyStyles.entry} key={n.id} data-state-details>
            <dt className={keyStyles.identifier}>
              {n.number}. <bdi>{n.id}</bdi>
            </dt>
            <dd className={keyStyles.name}>{n.label}</dd>
          </div>
        ))}
      </dl>
      <dl
        className={keyStyles.key}
        aria-label={t(labels, "state-machine.events")}
      >
        {params.transitions.map(({ from, to, event }, i) => (
          <div className={keyStyles.entry} key={i} data-transition-details>
            <dt className={keyStyles.identifier}>
              {t(labels, "state-machine.route", {
                from: byId.get(from)!.number,
                to: byId.get(to)!.number,
              })}
            </dt>
            <dd className={keyStyles.name}>
              <bdi>{event}</bdi>
            </dd>
          </div>
        ))}
      </dl>
    </>
  );
}
