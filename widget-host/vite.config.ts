import { build } from "esbuild";
import { defineConfig, type Plugin } from "vite";
import { resolve } from "node:path";

function inlineProgramWorker(): Plugin {
  const virtualModule = "\0virtual:grasp-program-worker";
  return {
    name: "inline-program-worker",
    resolveId(id) {
      if (id === "virtual:grasp-program-worker") return virtualModule;
    },
    async load(id) {
      if (id !== virtualModule) return;
      const { outputFiles } = await build({
        entryPoints: [resolve(import.meta.dirname, "src/program.worker.ts")],
        bundle: true,
        write: false,
        format: "iife",
        platform: "browser",
        target: "es2022",
        minify: true,
      });
      return `export default ${JSON.stringify(outputFiles[0].text)};`;
    },
  };
}

export default defineConfig({
  base: "./",
  esbuild: { jsx: "automatic" },
  plugins: [inlineProgramWorker()],
  build: { rollupOptions: { input: resolve(import.meta.dirname, "host.html") } },
});
