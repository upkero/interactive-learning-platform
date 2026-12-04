import { writeFileSync } from "node:fs";
import { isCanonicalHttpOrigin } from "../src/origin.mjs";

const appOrigin = process.env.APP_ORIGIN ?? "";
const parentOrigins = process.env.VITE_PARENT_ORIGINS ?? "";

if (!isCanonicalHttpOrigin(appOrigin)) {
  throw new Error("APP_ORIGIN must be a canonical HTTP(S) origin");
}

const parents = parentOrigins.split(",");
if (!parents.every(isCanonicalHttpOrigin)) {
  throw new Error("VITE_PARENT_ORIGINS must contain comma-separated canonical HTTP(S) origins");
}
if (!parents.includes(appOrigin)) {
  throw new Error("VITE_PARENT_ORIGINS must include APP_ORIGIN");
}

writeFileSync(process.argv[2], `window.__GRASP_PARENT_ORIGINS__=${JSON.stringify(parentOrigins)};\n`);
