import { defineConfig } from "vite";
import { resolve } from "node:path";
export default defineConfig({ esbuild: { jsx: "automatic" }, build: { rollupOptions: { input: resolve(import.meta.dirname, "host.html") } } });
