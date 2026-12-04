import { createServer } from "node:http";
import { readFileSync } from "node:fs";

const nginx = readFileSync(new URL("../../infra/nginx/grasp.conf", import.meta.url), "utf8");
const appBlock = nginx.split("server_name app.grasp.example;")[1]?.split("server_name grafana.grasp.example;")[0];
const csp = appBlock?.match(/add_header\s+Content-Security-Policy\s+"([^\"]+)"\s+always\s*;/)?.[1];
if (!csp) throw new Error("Missing app CSP in production nginx config");
const attempts = [];
const listen = (port, handler) => createServer(handler).listen(port, "127.0.0.1");
listen(4284, (request, response) => {
  const url = new URL(request.url, "http://127.0.0.1:4284");
  if (url.pathname === "/attempts") {
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify(attempts));
    return;
  }
  response.writeHead(200, { "Content-Type": "text/html", "Content-Security-Policy": url.searchParams.has("allow") ? "frame-src http://127.0.0.1:4283" : csp });
  response.end("<!doctype html><html><body></body></html>");
});
listen(4283, (request, response) => {
  const url = new URL(request.url, "http://127.0.0.1:4283");
  attempts.push(url.pathname + url.search);
  if (url.pathname === "/redirect") {
    const destination = url.searchParams.has("same") ? "http://127.0.0.1:4283/landing" : "http://127.0.0.1:4285/secret";
    response.writeHead(302, { Location: destination + url.search });
    response.end();
    return;
  }
  response.writeHead(200, { "Content-Type": "text/html" });
  response.end(`<!doctype html><html><body>widget<script>
    const p = new URL(location.href).searchParams;
    if (p.has('target')) location.assign(p.get('target'));
  </script></body></html>`);
});
listen(4285, (request, response) => {
  attempts.push("external" + request.url);
  response.writeHead(200, { "Content-Type": "text/html" });
  response.end("<!doctype html><title>attacker</title>");
});
