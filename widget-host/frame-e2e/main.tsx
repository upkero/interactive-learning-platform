import * as React from "react";
import { createRoot } from "react-dom/client";
import { WidgetFrame } from "../../frontend/src/entities/widget/ui/WidgetFrame";

const good = `const React = globalThis.__GRASP_DEPS__.react;
export default function Widget({params, mode, labels}) {
  const [count, setCount] = React.useState(0);
  React.useEffect(() => { document.body.dataset.mounts = String(Number(document.body.dataset.mounts || 0) + 1); }, []);
  return React.createElement('div', { id: 'widget', style: { height: '125px', color: 'var(--g-color-text)' } },
    React.createElement('button', { id: 'counter', onClick: () => setCount(count + 1) }, String(count)),
    React.createElement('span', { id: 'data' }, params.value + ':' + mode + ':' + labels.text));
}`;
const stuck = "await new Promise(() => {}); export default function Widget() {}";
const empty = "export default function Widget() { return null; }";


function App() {
  const [updated, setUpdated] = React.useState(false);
  const [theme, setTheme] = React.useState<"light" | "dark">("light");
  const search = new URLSearchParams(location.search);
  const code = search.has("stuck") ? stuck : search.has("empty") ? empty : good;
  return <>
    <button onClick={() => setTheme("dark")}>Dark theme</button>
    <button onClick={() => setUpdated(true)}>Update data</button>
    <WidgetFrame widgetId="test-widget" code={code} params={{ value: updated ? "new" : "old" }} mode={updated ? "steps" : "watch"} labels={{ text: updated ? "changed" : "initial" }}
      theme={theme} locale={updated ? "ru" : "en"} widgetsOrigin="http://127.0.0.1:4173"
      title="Test widget" fallback={<p role="alert">Widget unavailable</p>} />
  </>;
}

createRoot(document.getElementById("root")!).render(<App />);
