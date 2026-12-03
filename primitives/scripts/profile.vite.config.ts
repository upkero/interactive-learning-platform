import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";
const root = fileURLToPath(new URL("..", import.meta.url));
export default defineConfig({
  root,
  base: "./",
  resolve: { alias: { "react-dom/client": "react-dom/profiling" } },
  define: { "process.env.NODE_ENV": JSON.stringify("development") },
  build: {
    outDir: "storybook-static/profile",
    emptyOutDir: true,
    minify: false,
    cssCodeSplit: false,
    rollupOptions: {
      input: {
        index: `${root}/profiling.html`,
        app: `${root}/scripts/profile-app.tsx`,
      },
      output: {
        entryFileNames: "[name].js",
        assetFileNames: "[name][extname]",
      },
    },
  },
});
