import { useEffect, useState } from "react";
import { scaleBand, scaleLinear } from "d3";
import type { WidgetCommand, WidgetFrameModel, WidgetViewNode } from "@grasp/primitives/widget-program";

function Node({ node, path, frameRevision, send }: { node: WidgetViewNode; path: number[]; frameRevision: number; send: (command: WidgetCommand) => void }) {
  const change = (value?: boolean | string | number) => send({ type: "control", frameRevision, path, value });
  switch (node.kind) {
    case "row":
    case "column":
      return <div className={`program-${node.kind}`}>{node.children.map((child, index) =>
        <Node key={index} node={child} path={[...path, index]} frameRevision={frameRevision} send={send} />)}</div>;
    case "heading":
      return <h2 data-tone={node.tone}>{node.text}</h2>;
    case "text":
      return <p data-tone={node.tone}>{node.text}</p>;
    case "caption":
      return <small data-tone={node.tone}>{node.text}</small>;
    case "button":
      return <button type="button" onClick={() => change()}>{node.label}</button>;
    case "toggle":
      return <label><input type="checkbox" checked={node.value} onChange={(event) => change(event.currentTarget.checked)} /> {node.label}</label>;
    case "slider":
      return <label>{node.label} <input type="range" min={node.min} max={node.max} step={node.step} value={node.value}
        onChange={(event) => change(event.currentTarget.valueAsNumber)} /> <output>{node.value}</output></label>;
    case "choice":
      return <label>{node.label} <select value={node.value} onChange={(event) => change(event.currentTarget.value)}>
        {node.options.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select></label>;
    case "scene":
      return <svg role="img" aria-label={node.label} width={node.width} viewBox={`0 0 ${node.width} ${node.height}`}>
        {node.marks.map((mark, index) => {
          switch (mark.kind) {
            case "point": return <circle key={index} cx={mark.x} cy={mark.y} r={3} />;
            case "line": return <line key={index} x1={mark.x1} y1={mark.y1} x2={mark.x2} y2={mark.y2} stroke="currentColor" />;
            case "polyline": return <polyline key={index} points={mark.points.map(({ x, y }) => `${x},${y}`).join(" ")} fill="none" stroke="currentColor" />;
            case "rect": return <rect key={index} x={mark.x} y={mark.y} width={mark.width} height={mark.height} />;
            case "label": return <text key={index} x={mark.x} y={mark.y}>{mark.text}</text>;
          }
        })}
      </svg>;
    case "chart": {
      const categories = node.values.map(({ x }) => String(x));
      const bands = scaleBand(categories, [32, 368]).padding(0.25);
      const numbers = node.values.map(({ x }) => Number(x));
      const linear = scaleLinear([Math.min(...numbers), Math.max(...numbers)], [32, 368]);
      const ys = node.values.map(({ y }) => y);
      const height = scaleLinear([Math.min(0, ...ys), Math.max(0, ...ys)], [168, 12]);
      const points = node.values.map(({ x, y }) => ({
        x: typeof x === "number" ? linear(x) : bands(x)! + bands.bandwidth() / 2,
        y: height(y),
      }));
      const barWidth = typeof node.values[0].x === "number"
        ? Math.min(20, 300 / points.length)
        : bands.bandwidth();
      return <figure>
        <svg role="img" aria-label={node.label} width={400} viewBox="0 0 400 190">
          <path d={`M32 12V168M32 ${height(0)}H368`} fill="none" stroke="currentColor" />
          {node.display === "line" && <polyline points={points.map(({ x, y }) => `${x},${y}`).join(" ")} fill="none" stroke="currentColor" />}
          {points.map(({ x, y }, index) => node.display === "bars"
            ? <rect key={index} x={x - barWidth / 2} y={Math.min(y, height(0))} width={barWidth} height={Math.abs(y - height(0))} />
            : <circle key={index} cx={x} cy={y} r={3} />)}
        </svg>
        <figcaption>{node.axis}{node.unit && ` · ${node.unit}`}</figcaption>
      </figure>;
    }
  }
}

export function ProgramView({ model, send }: { model: WidgetFrameModel; send: (command: WidgetCommand) => void }) {
  const [playing, setPlaying] = useState(false);
  const ru = model.locale.split("-")[0] === "ru";
  const { frameRevision } = model;
  const canPlay = model.mode === "watch" && model.frame + 1 < model.count;
  useEffect(() => {
    if (!playing || !canPlay) return;
    const timer = setTimeout(() => send({ type: "step", frameRevision, direction: 1 }), model.intervalMs);
    return () => clearTimeout(timer);
  }, [playing, canPlay, frameRevision, model.intervalMs, send]);
  useEffect(() => {
    if (!canPlay) setPlaying(false);
  }, [canPlay]);
  const prediction = model.prediction;
  return <section className="program-column">
    {model.nodes.map((node, index) => <Node key={`${model.frameRevision}:${index}`} node={node} path={[index]} frameRevision={model.frameRevision} send={send} />)}
    {model.mode === "steps" && model.count > 1 && <div className="program-row">
      <button type="button" disabled={model.frame === 0} onClick={() => send({ type: "step", frameRevision, direction: -1 })}>{ru ? "Назад" : "Back"}</button>
      <output>{model.frame + 1} / {model.count}</output>
      <button type="button" disabled={model.frame + 1 === model.count} onClick={() => send({ type: "step", frameRevision, direction: 1 })}>{ru ? "Далее" : "Next"}</button>
    </div>}
    {model.mode === "watch" && model.count > 1 && <button type="button" disabled={!canPlay} onClick={() => setPlaying(!playing)}>
      {playing ? (ru ? "Пауза" : "Pause") : (ru ? "Смотреть" : "Play")}
    </button>}
    {prediction && <fieldset>
      <legend>{prediction.question}</legend>
      {prediction.options.map((label, option) => <button key={option} type="button" disabled={prediction.answer !== undefined}
        onClick={() => send({ type: "predict", option })}>{label}</button>)}
      {prediction.feedback && <p role="status">{prediction.feedback.correct ? (ru ? "Верно" : "Correct") : (ru ? "Неверно" : "Incorrect")}. {prediction.feedback.explanation}</p>}
    </fieldset>}
  </section>;
}
