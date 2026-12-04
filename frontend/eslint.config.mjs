import tseslint from "typescript-eslint";
import boundaries from "eslint-plugin-boundaries";
import nextPlugin from "@next/eslint-plugin-next";
import reactHooks from "eslint-plugin-react-hooks";

const sandboxRule = {
  meta: { type: "problem", schema: [], messages: { invalid: 'WidgetFrame iframe must use sandbox="allow-scripts".' } },
  create(context) {
    return {
      JSXOpeningElement(node) {
        if (node.name.type !== "JSXIdentifier" || node.name.name !== "iframe") return;
        const attrs = node.attributes.filter((attr) => attr.type === "JSXAttribute" && attr.name.name === "sandbox");
        if (attrs.length !== 1 || attrs[0].value?.type !== "Literal" || attrs[0].value.value !== "allow-scripts" || node.attributes.some((attr) => attr.type === "JSXSpreadAttribute")) {
          context.report({ node, messageId: "invalid" });
        }
      },
    };
  },
};

export default tseslint.config(
  ...tseslint.configs.strictTypeChecked,
  {
    ignores: ["**/*.test.ts", "**/*.test.tsx", "src/__tests__/**"],
  },
  {
    languageOptions: {
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
    plugins: {
      boundaries,
      "@next/next": nextPlugin,
      "react-hooks": reactHooks,
    },
    settings: {
      "import/resolver": {
        typescript: {
          project: "./tsconfig.json",
        },
      },
      "boundaries/elements": [
        { type: "app", pattern: "src/app/**" },
        { type: "feature", pattern: "src/features/*", capture: ["feature"] },
        { type: "entity", pattern: "src/entities/*", capture: ["entity"] },
        { type: "shared", pattern: "src/shared/**" },
      ],
      "boundaries/flag-as-external": {
        customSourcePatterns: ["@grasp/primitives/**"],
      },
    },
    rules: {
      ...nextPlugin.configs["core-web-vitals"].rules,
      "boundaries/element-types": [
        "error",
        {
          default: "disallow",
          rules: [
            {
              from: "app",
              allow: ["app", "feature", "entity", "shared", "external"],
            },
            { from: "feature", allow: ["entity", "shared", "external"] },
            { from: "entity", allow: ["entity", "shared", "external"] },
            { from: "shared", allow: ["shared", "external"] },
          ],
        },
      ],
      "boundaries/entry-point": [
        "error",
        {
          default: "disallow",
          rules: [
            {
              target: ["feature", "entity"],
              allow: "index.ts",
            },
            { target: ["app", "shared"], allow: "**" },
          ],
        },
      ],
      "boundaries/no-unknown": "error",
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              group: ["next/link", "next/navigation"],
              message: "Use @/shared/i18n/navigation instead",
            },
          ],
          paths: [
            {
              name: "next/link",
              message: "Use @/shared/i18n/navigation instead",
              importNames: ["default"],
            },
            {
              name: "next/navigation",
              message: "Use @/shared/i18n/navigation instead",
            },
          ],
        },
      ],
    },
  },
  {
    files: [
      "src/features/{upload,topics,questions,progress}/**/*.{ts,tsx}",
      "src/entities/document/guard/**/*.{ts,tsx}",
      "src/shared/lib/{use-debounced-value.ts,sse/useEventStream.ts}",
    ],
    rules: {
      "react-hooks/rules-of-hooks": "error",
      "react-hooks/exhaustive-deps": "error",
    },
  },
  {
    files: ["src/entities/widget/ui/WidgetFrame.tsx"],
    plugins: { grasp: { rules: { "widget-sandbox": sandboxRule } } },
    rules: { "grasp/widget-sandbox": "error" },
  },
  // Allow next/link and next/navigation in specific files
  {
    files: [
      "src/shared/i18n/navigation.ts",
      "src/shared/i18n/navigation-client.ts",
      "src/middleware.ts",
    ],
    rules: {
      "no-restricted-imports": "off",
    },
  }
);
