import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import rehypeSlug from "rehype-slug";
import remarkDirective from "remark-directive";
import remarkParse from "remark-parse";
import remarkRehype from "remark-rehype";
import { unified } from "unified";

const fixture = new URL(
  "../../backend/tests/support/fixtures/main_pass/section_headings.json",
  import.meta.url
);
const cases = JSON.parse(readFileSync(fixture, "utf8"));
const renderer = unified()
  .use(remarkParse)
  .use(remarkDirective)
  .use(remarkRehype)
  .use(rehypeSlug);

function collectSectionIds(node, ids) {
  if (node.type === "element" && ["h2", "h3"].includes(node.tagName)) {
    ids.push(node.properties.id);
  }
  for (const child of node.children ?? []) {
    collectSectionIds(child, ids);
  }
}

for (const { name, markdown, sections } of cases) {
  test("rehype-slug matches page section anchors for " + name, async () => {
    const tree = await renderer.run(renderer.parse(markdown));
    const ids = [];
    collectSectionIds(tree, ids);
    assert.deepEqual(
      ids,
      sections.map(([, anchor]) => anchor)
    );
  });
}
