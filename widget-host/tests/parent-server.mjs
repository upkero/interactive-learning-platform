import { createServer, get } from "node:http";

const attempts = [];
createServer((request, response) => {
  if (request.url === "/host/host.html" || request.url?.startsWith("/host/assets/")) {
    const upstream = get(`http://127.0.0.1:4173${request.url.slice("/host".length)}`, (asset) => {
      response.writeHead(asset.statusCode ?? 502, asset.headers);
      asset.pipe(response);
    });
    upstream.on("error", () => {
      response.writeHead(502);
      response.end();
    });
    return;
  }
  if (request.url === "/attempts") {
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify(attempts));
    return;
  }
  if (request.url?.startsWith("/attempt/")) attempts.push(request.url);
  response.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
  response.end("<!doctype html><html><body></body></html>");
}).listen(4174, "127.0.0.1");
