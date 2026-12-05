import { useId } from "react";
import { t } from "../../core/labels";
import type { SceneProps } from "../../core/types";
import type { Params } from "./schema";
import type { GraphFrame } from "./frames";
import styles from "../shared/Scene.module.css";
import labelStyles from "../shared/LabelKey.module.css";
import { needsLabelKey } from "./label-layout";
export function Scene({
  frame,
  params,
  labels,
}: SceneProps<Params, GraphFrame>) {
  const arrowId = useId();
  const useLabelKey =
    needsLabelKey(frame.nodes) ||
    params.messages.some(
      (message) =>
        Array.from(message.label).length > 28 ||
        /[^\x20-\x7e]/.test(message.label)
    );
  const byId = new Map(frame.nodes.map((n) => [n.id, n]));
  const m = frame.message,
    a = m ? byId.get(m.from)! : null,
    b = m ? byId.get(m.to)! : null;
  const distance = a && b ? Math.max(1, Math.hypot(b.x - a.x, b.y - a.y)) : 1;
  const inset = Math.min(30, distance / 3);
  const ux = a && b ? (b.x - a.x) / distance : 0;
  const uy = a && b ? (b.y - a.y) / distance : 0;
  return (
    <>
      <svg
        viewBox="0 0 500 360"
        className={styles.scene}
        role="img"
        data-stage={frame.stage}
        aria-label={t(labels, frame.captionKey, frame.captionVars)}
      >
        <defs>
          <marker
            id={arrowId}
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="4"
            markerHeight="4"
            orient="auto-start-reverse"
          >
            <path
              d="M0 0L10 5L0 10Z"
              fill={
                frame.stage === "lost"
                  ? "var(--g-color-danger)"
                  : "var(--g-viz-active)"
              }
            />
          </marker>
        </defs>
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
              data-message-edge="true"
              data-from={m!.from}
              data-to={m!.to}
              markerEnd={`url(#${arrowId})`}
              x1={a.x + ux * inset}
              y1={a.y + uy * inset}
              x2={b.x - ux * inset}
              y2={b.y - uy * inset}
              className={`${styles.highlight} ${frame.stage === "lost" ? styles.danger : ""}`}
            />
            {!useLabelKey && (
              <text
                data-message-label="true"
                x={250}
                y={335}
                className={styles.label}
              >
                {m!.label} {frame.stage === "lost" ? "×" : ""}
              </text>
            )}
            <circle
              r={7}
              className={`${styles.node} ${styles.active} ${frame.stage === "lost" ? styles.danger : ""}`}
              style={{
                transform: `translate(${frame.stage === "delivered" ? b.x : (a.x + b.x) / 2}px, ${frame.stage === "delivered" ? b.y : (a.y + b.y) / 2}px)`,
              }}
            />
          </g>
        )}
        {frame.nodes.map((n, index) => (
          <g key={n.id}>
            {useLabelKey && (
              <title>
                {n.id}: {n.label}
              </title>
            )}
            <circle
              cx={n.x}
              cy={n.y}
              r={22}
              className={`${styles.node} ${m?.to === n.id ? styles.active : ""}`}
            />
            {!useLabelKey && (
              <text
                data-node-label={n.id}
                x={n.x}
                y={n.y + 38}
                className={styles.label}
              >
                {n.label}
              </text>
            )}
            <text
              data-node-badge={n.id}
              x={n.x}
              y={n.y}
              className={styles.label}
            >
              {useLabelKey ? index + 1 : n.id}
            </text>
          </g>
        ))}
      </svg>
      {useLabelKey && (
        <>
          {m && (
            <p data-message-label="true" className={labelStyles.message}>
              {m.label}
              {frame.stage === "lost" ? " ×" : ""}
            </p>
          )}
          <div
            role="group"
            aria-label={t(labels, "graph-messages.participants")}
          >
            <dl className={labelStyles.key}>
              {frame.nodes.map((node, index) => (
                <div
                  key={node.id}
                  className={labelStyles.entry}
                  data-node-details={node.id}
                >
                  <dt className={labelStyles.identifier}>
                    <span aria-hidden="true">{index + 1}. </span>
                    <bdi data-full-node-id>{node.id}</bdi>
                  </dt>
                  <dd className={labelStyles.name} data-full-node-name>
                    {node.label}
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        </>
      )}
    </>
  );
}
