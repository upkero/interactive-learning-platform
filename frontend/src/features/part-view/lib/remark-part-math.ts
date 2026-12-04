import { mathFromMarkdown } from "mdast-util-math";
import { math } from "micromark-extension-math";
import type { Processor } from "unified";

function isDigit(code: number | null) {
  return code !== null && code >= 48 && code <= 57;
}

function isHorizontalSpace(code: number | null) {
  // Micromark represents tabs and their virtual spaces as -2 and -1.
  return code === 32 || code === -2 || code === -1;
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
    const checkForAmount = effects.check(
      {
        partial: true,
        tokenize(probe, found, missing) {
          const scan: typeof found = (code) => {
            if (isHorizontalSpace(code)) {
              probe.consume(code);
              return scan;
            }
            probe.exit("space");
            return isDigit(code) ? found(code) : missing(code);
          };
          return (code) => {
            probe.enter("space");
            return scan(code);
          };
        },
      },
      nok,
      ok
    );

    return tokenize.call(
      this,
      effects,
      (next) => {
        const source = this.sliceSerialize({ start, end: this.now() });
        if (source.startsWith("$$")) return ok(next);
        if (isDigit(next)) return nok(next);

        const amount = /^\$\s*\d+(?:[.,]\d+)*(?=[\s.,;:!?])/u.exec(source);
        if (!amount) return ok(next);
        const continuation = source.slice(amount[0].length);
        if (!/^[\s.,;:!?]*\p{L}{2}/u.test(continuation)) return ok(next);

        const paddedStart = /^\$\s/u.test(source);
        const paddedEnd = /\s\$$/u.test(source);
        const prefixedStart =
          paddedStart &&
          previous !== null &&
          /[A-Za-z]/.test(String.fromCharCode(previous));
        if (
          paddedStart !== paddedEnd ||
          prefixedStart ||
          (paddedEnd && /^[.!?]\s/u.test(continuation))
        ) {
          return nok(next);
        }

        // The second dollar can introduce a spaced amount, even after a
        // currency prefix such as A or US. Probe without consuming it.
        if (
          !isHorizontalSpace(next) ||
          (!paddedEnd && !/\b[A-Z]{1,3}\$$/u.test(source))
        ) {
          return ok(next);
        }
        return checkForAmount(next);
      },
      nok
    );
  };

  const data = this.data();
  (data.micromarkExtensions ??= []).push(syntax);
  (data.fromMarkdownExtensions ??= []).push(mathFromMarkdown());
}
