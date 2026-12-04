import { defineConfig } from "vite";
import { resolve } from "node:path";
export default defineConfig({ base: "./", esbuild: { jsx: "automatic" }, build: { rollupOptions: { input: resolve(import.meta.dirname, "host.html") } } });
