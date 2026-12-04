import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { nginxConfig } from "../src/csp.ts";
if (readFileSync(fileURLToPath(new URL("../nginx/default.conf.template", import.meta.url)), "utf8") !== nginxConfig()) {
  throw new Error("nginx template differs from csp.ts; regenerate it");
}
