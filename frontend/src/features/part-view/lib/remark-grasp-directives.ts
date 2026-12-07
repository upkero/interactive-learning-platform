import type {} from "mdast-util-directive";
import type { Root } from "mdast";
import { SKIP, visit } from "unist-util-visit";

const GRASP_DIRECTIVES = ["widget", "image", "quiz"] as const;
type DirectiveName = (typeof GRASP_DIRECTIVES)[number];
export type DirectiveReferences = Record<
  DirectiveName,
  (key: string) => boolean
>;

export function remarkGraspDirectives(
  references?: DirectiveReferences,
  reportInvalid = true
) {
  return (tree: Root) => {
    visit(tree, (node, index, parent) => {
      if (!parent || index === undefined) return;
      if (
        node.type !== "leafDirective" &&
        node.type !== "containerDirective" &&
        node.type !== "textDirective"
      )
        return;

      const name = GRASP_DIRECTIVES.find((name) => name === node.name);
      const key = node.attributes?.ref || node.attributes?.id;
      if (
        node.type !== "textDirective" &&
        name &&
        key &&
        (!references || references[name](key))
      ) {
        node.data = {
          hName: "grasp-" + name,
          hProperties: { "data-key": key },
          hChildren: [],
        };
        return SKIP;
      }

      if (reportInvalid)
        console.warn("grasp.markdown.directive", {
          directive: node.name,
          ref: key,
          reason: !name
            ? "unknown_directive"
            : node.type === "textDirective"
              ? "inline_directive"
              : !key
                ? "missing_reference"
                : "unresolved_reference",
        });
      parent.children.splice(index, 1);
      return [SKIP, index];
    });
  };
}
