import { mathFromMarkdown } from "mdast-util-math";
import { math } from "micromark-extension-math";
import type { Processor } from "unified";

function isCurrencySpan(
  source: string,
  previous: number | null,
  next: number | null
) {
  if (source.startsWith("$$")) return false;
  // A closing dollar immediately followed by a digit starts another amount.
  if (next !== null && next >= 48 && next <= 57) return true;
  const amount = /^\$\s*\d+(?:[.,]\d+)*(?=[\s.,;:!?])/u.exec(source);
  if (!amount) return false;

  // An amount may be at either end of a dollar pair that crosses prose.
  // Keep symmetric padding for TeX, including in published headings.
  const paddedStart = /^\$\s/u.test(source);
  const paddedEnd = /\s\$$/u.test(source);
  const prefixedStart =
    paddedStart &&
    previous !== null &&
    /[A-Za-z]/.test(String.fromCharCode(previous));
  const prefixedEnd =
    next === 32 && /\b(?:US|CA|AU|NZ|HK|SG|MX|NT)\$$/u.test(source);
  const crossesProse = /^[\s.,;:!?]*\p{L}{2}/u.test(
    source.slice(amount[0].length)
  );
  return (
    prefixedEnd ||
    (crossesProse && (paddedStart !== paddedEnd || prefixedStart))
  );
}

export function remarkPartMath(this: Processor) {
  const syntax = math();
  const dollar = 36;
  const inline = syntax.text?.[dollar];
  if (!inline || Array.isArray(inline)) return;

  const tokenize = inline.tokenize;
  inline.tokenize = function (effects, ok, nok) {
    const start = this.now();
    const previous = this.previous;
    return tokenize.call(
      this,
      effects,
      (next) => {
        const source = this.sliceSerialize({ start, end: this.now() });
        return isCurrencySpan(source, previous, next) ? nok(next) : ok(next);
      },
      nok
    );
  };

  const data = this.data();
  (data.micromarkExtensions ??= []).push(syntax);
  (data.fromMarkdownExtensions ??= []).push(mathFromMarkdown());
}
