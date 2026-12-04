// @vitest-environment node
import { mkdtemp, rm, writeFile } from "node:fs/promises";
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

  it.each(["features/auth", "entities/user"])(
    "rejects a nested index in %s",
    async (slice) => {
      const fixture = await mkdtemp(`src/${slice}/lint-fixture-`);
      try {
        await writeFile(`${fixture}/index.ts`, "export {};\n");
        const eslint = new ESLint();
        const [result] = await eslint.lintText(
          `import "@/${fixture.slice("src/".length)}/index";\n`,
          { filePath: "src/app/layout.tsx" }
        );
        expect(
          result.messages.some(
            ({ ruleId }) => ruleId === "boundaries/entry-point"
          )
        ).toBe(true);
      } finally {
        await rm(fixture, { recursive: true, force: true });
      }
    },
    20_000
  );
});
