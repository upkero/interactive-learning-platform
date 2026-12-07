import type { Element, Root } from "hast";
import rehypeSlug from "rehype-slug";
import remarkDirective from "remark-directive";
import remarkGfm from "remark-gfm";
import remarkParse from "remark-parse";
import remarkRehype from "remark-rehype";
import { unified } from "unified";
import { visit } from "unist-util-visit";
import {
  remarkGraspDirectives,
  type DirectiveReferences,
} from "./remark-grasp-directives";

function forEachHeading(tree: Root, apply: (heading: Element) => void) {
  visit(tree, "element", (node) => {
    if (/^h[1-6]$/.test(node.tagName)) apply(node);
  });
}

export function rehypePublishedHeadings(references: DirectiveReferences) {
  const legacy = unified()
    .use(remarkParse)
    .use(remarkGfm)
    .use(remarkDirective)
    .use(remarkGraspDirectives, references, false)
    .use(remarkRehype)
    .use(rehypeSlug);

  return (tree: Root, file: { value: string | Uint8Array }) => {
    if (typeof file.value !== "string" || !file.value.includes("$")) return;

    // Published IDs were allocated before math syntax existed. Pair the same
    // headings by source offset so spacing, escapes and duplicate suffixes survive.
    const published = new Map<number, string>();
    forEachHeading(legacy.runSync(legacy.parse(file.value)), (heading) => {
      const offset = heading.position?.start.offset;
      const id = heading.properties.id;
      if (offset !== undefined && typeof id === "string") {
        published.set(offset, id);
      }
    });

    const taken = new Set(published.values());
    forEachHeading(tree, (heading) => {
      const offset = heading.position?.start.offset;
      const publishedId =
        offset === undefined ? undefined : published.get(offset);
      if (publishedId !== undefined) {
        heading.properties.id = publishedId;
        return;
      }

      const base = heading.properties.id;
      if (typeof base !== "string") return;
      let id = base;
      for (let suffix = 1; taken.has(id); suffix++)
        id = `${base}-${String(suffix)}`;
      taken.add(id);
      heading.properties.id = id;
    });
  };
}
