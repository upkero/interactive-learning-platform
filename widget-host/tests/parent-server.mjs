import { createServer } from "node:http";

const attempts = [];
createServer((request, response) => {
  if (request.url === "/attempts") {
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify(attempts));
    return;
  }
  if (request.url?.startsWith("/attempt/")) attempts.push(request.url);
  response.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
  response.end("<!doctype html><html><body></body></html>");
}).listen(4174, "127.0.0.1");
