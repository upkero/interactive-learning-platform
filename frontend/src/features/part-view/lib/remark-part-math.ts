import { mathFromMarkdown } from "mdast-util-math";
import { math } from "micromark-extension-math";
import type { Processor } from "unified";

function isDigit(code: number | null) {
  return code !== null && code >= 48 && code <= 57;
}

export function remarkPartMath(this: Processor) {
  const syntax = math();
  const dollar = 36;
  const inline = syntax.text?.[dollar];
  if (!inline || Array.isArray(inline)) return;

  const tokenize = inline.tokenize;
  inline.tokenize = function (effects, ok, nok) {
    const start = this.now();
    return tokenize.call(
      this,
      effects,
      (next) => {
        const source = this.sliceSerialize({ start, end: this.now() });
        // A single dollar next to a digit belongs to the price. Use two
        // dollars for numeric formulas such as $$2 + 2$$.
        if (
          !source.startsWith("$$") &&
          (/^\$\d/.test(source) || isDigit(next))
        ) {
          return nok(next);
        }
        return ok(next);
      },
      nok
    );
  };

  const data = this.data();
  (data.micromarkExtensions ??= []).push(syntax);
  (data.fromMarkdownExtensions ??= []).push(mathFromMarkdown());
}
