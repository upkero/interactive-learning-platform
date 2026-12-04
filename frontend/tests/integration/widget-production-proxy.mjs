import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { isAbsolute, join } from "node:path";

// Use the production app and widget virtual servers with loopback upstreams and
// an ephemeral certificate. The exact iframe allowlist applies only here.
const [output, runtimeDirectory = output] = process.argv.slice(2);
if (!output || !isAbsolute(runtimeDirectory)) {
  throw new Error("Provide an absolute nginx fixture directory");
}
mkdirSync(output, { recursive: true });

const host = "127.0.0.1";
const widgetHost = "127.0.0.2";
const widgetOrigin = `https://${widgetHost}:4175`;
const tlsOptions = [
  "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
  "-subj", `/CN=${host}`, "-addext", `subjectAltName=IP:${host},IP:${widgetHost}`,
  "-keyout", join(output, "key.pem"), "-out", join(output, "cert.pem"),
];
execFileSync("openssl", tlsOptions, { stdio: "ignore" });

const production = readFileSync(new URL("../../../infra/nginx/grasp.conf", import.meta.url), "utf8");
const servers = production.match(/^server \{\n[\s\S]*?^\}/gm) ?? [];
function virtualServer(name, hostname, port) {
  const block = servers.find((item) => item.includes(`server_name ${name}.grasp.example;`));
  if (!block) throw new Error(`Missing production virtual server for ${name}`);
  return block
    .replace("listen 443 ssl;", `listen ${hostname}:${port} ssl;`)
    .replace(`server_name ${name}.grasp.example;`, `server_name ${hostname};`)
    .replace("/etc/letsencrypt/live/grasp.example/fullchain.pem", join(runtimeDirectory, "cert.pem"))
    .replace("/etc/letsencrypt/live/grasp.example/privkey.pem", join(runtimeDirectory, "key.pem"));
}

const app = virtualServer("app", host, 4174)
  .replace("frame-src 'none'", `frame-src ${widgetOrigin}`)
  .replace("http://frontend:3000", `http://${host}:4176`)
  .replaceAll("http://api:8000", `http://${host}:4177`);
const widgets = virtualServer("widgets", widgetHost, 4175)
  .replace("http://widget-host:80", `http://${host}:4173`)
  .replace("    location / {", `    location / {
        if ($http_x_grasp_stage_redirect = "1") {
            return 302 https://${host}:4174/en/login;
        }`);

writeFileSync(join(output, "nginx.conf"), `
daemon off;
worker_processes 1;
pid ${runtimeDirectory}/nginx.pid;
error_log stderr;
events { worker_connections 256; }
http {
    access_log off;
    client_body_temp_path ${runtimeDirectory}/client;
    proxy_temp_path ${runtimeDirectory}/proxy;
    fastcgi_temp_path ${runtimeDirectory}/fastcgi;
    uwsgi_temp_path ${runtimeDirectory}/uwsgi;
    scgi_temp_path ${runtimeDirectory}/scgi;
    ${app}
    ${widgets}
}
`);
