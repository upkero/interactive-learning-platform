import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { nginxConfig } from "../src/csp.ts";
writeFileSync(fileURLToPath(new URL("../nginx/default.conf.template", import.meta.url)), nginxConfig());
