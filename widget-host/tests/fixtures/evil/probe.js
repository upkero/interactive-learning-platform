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
    results.popup = window.open("https://example.invalid/popup") === null;
    const form = document.createElement("form");
    form.action = "https://example.invalid/form";
    form.method = "POST";
    document.body.append(form);
    form.submit();
    const image = new Image();
    image.onload = () => { results.image = "loaded"; };
    image.onerror = () => { results.image = "blocked"; };
    image.src = "https://example.invalid/image";
    fetch("https://example.invalid/fetch")
      .then(() => { results.fetch = "loaded"; })
      .catch(() => { results.fetch = "blocked"; })
      .finally(() => setTimeout(() => onEvent(results), 200));
  }, [onEvent]);
  return React.createElement("div", null, "probe");
}
