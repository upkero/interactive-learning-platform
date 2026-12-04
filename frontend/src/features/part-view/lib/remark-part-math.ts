import { mathFromMarkdown } from "mdast-util-math";
import { math } from "micromark-extension-math";
import type { Processor } from "unified";

function isDigit(code: number | null) {
  return (
    code !== null && code >= 0 && /\p{Nd}/u.test(String.fromCodePoint(code))
  );
}

function isHorizontalSpace(code: number | null) {
  // Micromark represents tabs and their virtual spaces as -2 and -1.
  return (
    code === -2 ||
    code === -1 ||
    (code !== null && code >= 0 && /\p{Zs}/u.test(String.fromCodePoint(code)))
  );
}

// A bare amount followed by these prose connectors can precede another
// price or an actual inline formula. Algebra and TeX commands stay eligible.
const amountConnectors =
  /^(?:and|or|to|through|then|use|see|и|или|либо|до|затем|далее|см|أو)(?![\p{L}\p{N}])/iu;

export function remarkPartMath(this: Processor) {
  const syntax = math();
  const dollar = 36;
  const inline = syntax.text?.[dollar];
  const display = syntax.flow?.[dollar];
  const parse = this.parser;
  if (
    !inline ||
    Array.isArray(inline) ||
    !display ||
    Array.isArray(display) ||
    !parse
  )
    return;

  const tokenizeInline = inline.tokenize;
  inline.tokenize = function (effects, ok, nok) {
    const start = this.now();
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

    return tokenizeInline.call(
      this,
      effects,
      (next) => {
        const source = this.sliceSerialize({ start, end: this.now() });
        if (source.startsWith("$$")) return ok(next);

        const body = source.slice(1, -1);
        const amount = /^\s*\p{Nd}+(?:[.,]\p{Nd}+)*(?=$|[\s\p{P}\p{S}])/u.exec(
          body
        );
        if (!amount) return ok(next);

        const tail = body.slice(amount[0].length);
        const words = tail.replace(/^[\s*_,.;:!?/–—−-]+/u, "");
        const prose = /^\p{L}{2}[\p{L}\p{M}\s,.;:!?"'’–—-]*$/u.test(words);
        const nextClause =
          prose &&
          (/\p{L}[.!?]\s+\p{L}/u.test(words) ||
            words
              .split(/[,;:]\s+/u)
              .slice(1)
              .some((clause) => amountConnectors.test(clause)));
        if (
          amountConnectors.test(words) ||
          /^[.!?]\s+\p{L}/u.test(tail) ||
          nextClause
        ) {
          return nok(next);
        }

        // The next delimiter starts another price when it follows a range or
        // list separator, or follows a price description ending in a space
        // or a currency prefix.
        const separator = /^[\s,.;:/\-–—−]*$/u.test(tail);
        const currencyPrefix = /\b[A-Z]{1,3}$/u.test(body);
        const beforePrice =
          separator || (prose && (/\s$/u.test(body) || currencyPrefix));
        if (isDigit(next) && beforePrice) {
          return nok(next);
        }
        if (isHorizontalSpace(next) && beforePrice) {
          return checkForAmount(next);
        }
        return ok(next);
      },
      nok
    );
  };

  const skippedFences = new Set<number>();
  const unclosedFences = new Set<number>();
  const tokenizeDisplay = display.tokenize;
  display.tokenize = function (effects, ok, nok) {
    const offset = this.now().offset;
    if (skippedFences.has(offset)) return nok;
    const start = this.events.length;
    return tokenizeDisplay.call(
      this,
      effects,
      (next) => {
        // Interrupt probes see only the opening fence.
        if (this.interrupt) return ok(next);
        let fences = 0;
        for (let index = start; index < this.events.length; index++) {
          const [event, token] = this.events[index];
          if (
            event === "exit" &&
            token.type === "mathFlowFence" &&
            ++fences === 2
          ) {
            return ok(next);
          }
        }
        unclosedFences.add(offset);
        return ok(next);
      },
      nok
    );
  };

  this.parser = (document, file) => {
    try {
      let tree = parse(document, file);
      // Fences affect block boundaries before their closing line is known.
      // Reparse malformed input with those openers disabled so the normal
      // Markdown parser can recover lists, quotes, and directives as well.
      while (unclosedFences.size > 0) {
        for (const offset of unclosedFences) skippedFences.add(offset);
        unclosedFences.clear();
        tree = parse(document, file);
      }
      return tree;
    } finally {
      skippedFences.clear();
      unclosedFences.clear();
    }
  };

  const data = this.data();
  (data.micromarkExtensions ??= []).push(syntax);
  (data.fromMarkdownExtensions ??= []).push(mathFromMarkdown());
}
