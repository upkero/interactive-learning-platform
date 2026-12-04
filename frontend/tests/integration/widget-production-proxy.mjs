import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createServer, request } from "node:http";
import { createServer as createTlsServer } from "node:https";
import { tmpdir } from "node:os";
import { join } from "node:path";

// Loopback fixture for a production Next build and the separately served widget artifact.
const host = "127.0.0.1";
const widgetPort = 4175;
const widgetOrigin = `https://${host}:${widgetPort}`;

function forward(port, extraHeaders = {}) {
  return (incoming, outgoing) => {
    const upstream = request({
      host, port, path: incoming.url, method: incoming.method, headers: incoming.headers,
    }, (response) => {
      outgoing.writeHead(response.statusCode, { ...response.headers, ...extraHeaders });
      response.pipe(outgoing);
    });
    upstream.on("error", () => outgoing.writeHead(502, extraHeaders).end());
    incoming.pipe(upstream);
  };
}

const certDir = mkdtempSync(join(tmpdir(), "grasp-widget-tls-"));
const certPath = join(certDir, "cert.pem");
const keyPath = join(certDir, "key.pem");
try {
  execFileSync("openssl", [
    "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
    "-subj", `/CN=${host}`, "-addext", `subjectAltName=IP:${host}`,
    "-keyout", keyPath, "-out", certPath,
  ], { stdio: "ignore" });
  createTlsServer({ cert: readFileSync(certPath), key: readFileSync(keyPath) }, forward(4173))
    .listen(widgetPort, host);
} finally {
  rmSync(certDir, { recursive: true, force: true });
}

createServer(forward(4176, { "content-security-policy": `frame-src ${widgetOrigin}` }))
  .listen(4174, host);
