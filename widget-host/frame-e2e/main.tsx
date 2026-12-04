import * as React from "react";
import { createRoot } from "react-dom/client";
import { WidgetFrame } from "../../frontend/src/entities/widget/ui/WidgetFrame";

const good = `const React = globalThis.__GRASP_DEPS__.react;
export default function Widget({params, mode, labels}) {
  const [count, setCount] = React.useState(0);
  React.useEffect(() => { document.body.dataset.mounts = String(Number(document.body.dataset.mounts || 0) + 1); }, []);
  const value = typeof params.value === 'number' ? (Object.is(params.value, -0) ? 'negative zero' : 'positive zero') : params.value;
  return React.createElement('div', { id: 'widget', style: { height: '125px', margin: '24px 0', color: 'var(--g-color-text)' } },
    React.createElement('button', { id: 'counter', onClick: () => setCount(count + 1) }, String(count)),
    React.createElement('span', { id: 'data' }, value + ':' + mode + ':' + labels.text));
}`;
const neverResolvingImport = `document.body.dataset.importStarted = 'true';
await new Promise(() => {});
export default function Widget() {}`;
const empty = "export default function Widget() { return null; }";
const renderError = `const React = globalThis.__GRASP_DEPS__.react;
export default function Widget() {
  const [shouldThrow, setShouldThrow] = React.useState(false);
  if (shouldThrow) throw new Error('Private widget render failure');
  return React.createElement('button', { onClick: () => setShouldThrow(true) }, 'Trigger render error');
}`;

function App() {
  const [updated, setUpdated] = React.useState(false);
  const [zero, setZero] = React.useState(-0);
  const [theme, setTheme] = React.useState<"light" | "dark">("light");
  const search = new URLSearchParams(location.search);
  const code = search.has("stuck") ? neverResolvingImport :
    search.has("empty") ? empty : search.has("render-error") ? renderError : good;
  const value = search.has("signed-zero") ? zero : updated ? "new" : "old";
  const params = React.useMemo(() => ({ value }), [value]);
  const labels = React.useMemo(() => ({ text: updated ? "changed" : "initial" }), [updated]);
  return <>
    <button onClick={() => setTheme("dark")}>Dark theme</button>
    <button onClick={() => setUpdated(true)}>Update data</button>
    {search.has("signed-zero") && <button onClick={() => setZero(0)}>Set positive zero</button>}
    <WidgetFrame widgetId="test-widget" code={code} params={params} mode={updated ? "steps" : "watch"} labels={labels}
      theme={theme} locale={updated ? "ru" : "en"} widgetsOrigin="http://127.0.0.1:4173"
      title="Test widget" fallback={<p role="alert">Widget unavailable</p>} />
  </>;
}

createRoot(document.getElementById("root")!).render(<App />);
