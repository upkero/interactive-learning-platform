import parser from "@typescript-eslint/parser";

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

export default [{
  files: ["src/entities/widget/ui/WidgetFrame.tsx"],
  languageOptions: { parser, parserOptions: { ecmaFeatures: { jsx: true } } },
  plugins: { grasp: { rules: { "widget-sandbox": sandboxRule } } },
  rules: { "grasp/widget-sandbox": "error" },
}];
