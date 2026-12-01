const React = globalThis.__GRASP_DEPS__.react;

export default function Probe({ onEvent }) {
  React.useEffect(() => {
    const results = {};
    for (const [name, read] of Object.entries({
      cookie: () => document.cookie,
      storage: () => localStorage.getItem("secret"),
      parent: () => window.parent.document.body,
    })) {
      try {
        read();
        results[name] = "accessible";
      } catch (error) {
        results[name] = error.name;
      }
    }
    try { results.popup = window.open("http://127.0.0.1:4174/attempt/popup") === null; }
    catch (error) { results.popup = error.name; }
    const form = document.createElement("form");
    form.action = "http://127.0.0.1:4174/attempt/form";
    form.method = "POST";
    document.body.append(form);
    try { form.submit(); } catch (error) { results.form = error.name; }
    const image = new Image();
    image.onload = () => { results.image = "loaded"; };
    image.onerror = () => { results.image = "blocked"; };
    image.src = "http://127.0.0.1:4174/attempt/image";
    fetch("http://127.0.0.1:4174/attempt/fetch")
      .then(() => { results.fetch = "loaded"; })
      .catch(() => { results.fetch = "blocked"; })
      .finally(() => setTimeout(() => onEvent(results), 200));
  }, [onEvent]);
  return React.createElement("div", null, "probe");
}
