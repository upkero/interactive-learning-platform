import * as React from "react";
import { createRoot } from "react-dom/client";
import { WidgetFrame } from "../../frontend/src/entities/widget/ui/WidgetFrame";

const good = `const React = globalThis.__GRASP_DEPS__.react;
export default function Widget() {
  return React.createElement('div', { id: 'widget', style: { height: '125px', color: 'var(--g-color-text)' } }, 'Visible widget');
}`;
const stuck = "await new Promise(() => {}); export default function Widget() {}";
const empty = "export default function Widget() { return null; }";
const params = {};
const labels = {};

function App() {
  const [theme, setTheme] = React.useState<"light" | "dark">("light");
  const search = new URLSearchParams(location.search);
  const code = search.has("stuck") ? stuck : search.has("empty") ? empty : good;
  return <>
    <button onClick={() => setTheme("dark")}>Dark theme</button>
    <WidgetFrame widgetId="test-widget" code={code} params={params} mode="watch" labels={labels}
      theme={theme} locale="en" widgetsOrigin="http://127.0.0.1:4173"
      title="Test widget" fallback={<p role="alert">Widget unavailable</p>} />
  </>;
}

createRoot(document.getElementById("root")!).render(<App />);
