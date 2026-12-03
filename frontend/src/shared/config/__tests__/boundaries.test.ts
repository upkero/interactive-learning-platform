// @vitest-environment node
import { ESLint } from "eslint";
import { describe, expect, it } from "vitest";

describe("FSD boundaries", () => {
  it.each([
    [
      "src/features/materials/ui/MaterialsContent.tsx",
      "@/features/auth",
      "boundaries/element-types",
    ],
    [
      "src/app/layout.tsx",
      "@/features/auth/ui/LoginForm",
      "boundaries/entry-point",
    ],
    ["src/shared/ui/index.ts", "@/entities/user", "boundaries/element-types"],
  ])(
    "rejects %s importing %s",
    async (filePath, source, ruleId) => {
      const eslint = new ESLint();
      const [result] = await eslint.lintText(`import "${source}";\n`, {
        filePath,
      });
      expect(result.messages).toEqual(
        expect.arrayContaining([expect.objectContaining({ ruleId })])
      );
    },
    20_000
  );
});
