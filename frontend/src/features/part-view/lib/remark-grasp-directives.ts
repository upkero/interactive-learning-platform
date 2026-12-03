import type {} from "mdast-util-directive";
import type { Root } from "mdast";
import { SKIP, visit } from "unist-util-visit";

const GRASP_DIRECTIVES = new Set(["widget", "image", "quiz"]);

export function remarkGraspDirectives() {
  return (tree: Root) => {
    visit(tree, (node, index, parent) => {
      if (!parent || index === undefined) return;
      if (
        node.type !== "leafDirective" &&
        node.type !== "containerDirective" &&
        node.type !== "textDirective"
      )
        return;

      const key = node.attributes?.ref || node.attributes?.id;
      if (
        node.type !== "textDirective" &&
        GRASP_DIRECTIVES.has(node.name) &&
        key
      ) {
        node.data = {
          hName: "grasp-" + node.name,
          hProperties: { "data-key": key },
          hChildren: [],
        };
        return SKIP;
      }

      parent.children.splice(index, 1);
      return [SKIP, index];
    });
  };
}
