import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    include: ["src/**/*.test.{ts,tsx}"],
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    coverage: {
      provider: "v8",
      include: [
        "src/primitives/*/frames.ts",
        "src/primitives/graph-messages/label-layout.ts",
        "src/primitives/tree-ops/{bst,avl,heap,btree,model,trace,layout}.ts",
      ],
      reporter: ["text", "html", "json-summary"],
      thresholds: {
        perFile: true,
        lines: 90,
        statements: 90,
        functions: 90,
        branches: 90,
      },
    },
  },
});
