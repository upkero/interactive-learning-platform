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

const amountStart =
  /^\s*\p{Nd}+(?:[.,]\p{Nd}+|[ \u00a0\u2009\u202f]\p{Nd}{3}(?!\p{Nd}))*(?=$|[\s\p{P}\p{S}])/u;
const descriptionStart =
  /^[\s\p{Nd}()[\],.;:!?"'“”‘’*_–—-]*(\p{L}\p{M}*(?:\p{L}\p{M}*)+)/u;
const rateUnit = String.raw`(?:\p{Nd}+(?:[.,]\p{Nd}+|[ \u00a0\u2009\u202f]\p{Nd}{3}(?!\p{Nd}))*\s*)?(\p{L}[\p{L}\p{M}]*)`;
const denominatorStart = new RegExp(String.raw`^\s*/\s*${rateUnit}`, "u");
const groupedRateBeforeProse = new RegExp(
  String.raw`^\s*/\s*\(\s*${rateUnit}\s*\)[\s,.;:–—-]+(\p{L}\p{M}*(?:\p{L}\p{M}*)+)`,
  "u"
);
const functionOperand = /^(?:[\\([{]|\p{Nd}|\p{L}\p{M}*(?![\p{L}\p{M}]))/u;
const mathFunction =
  /^(?:sin|cos|tan|cot|sec|csc|arcsin|arccos|arctan|sinh|cosh|tanh|log|ln|exp|lim|max|min|gcd|lcm|mod|det|dim|ker|deg|arg)$/u;
const measurementUnit =
  /^(?:m|s|h|g|mm|cm|km|mg|kg|ms|ns|min|Hz|kHz|MHz|GHz|mol|Pa|kPa|MPa|bar|mL|L|kJ|eV|mV|kW|г|кг|мм|см|км|мл)$/u;
const mathOperator = /^[\\+−*=^_<>/{×÷·⋅≤≥≠≈±∓-]\s*\S/u;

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
        const amount = amountStart.exec(body);
        if (!amount) return ok(next);

        const tail = body.slice(amount[0].length);
        // A complete grouped denominator stays math. A grouped unit followed
        // by prose can instead be part of a price description.
        const groupedRate = groupedRateBeforeProse.exec(tail);
        if (
          groupedRate &&
          (measurementUnit.test(groupedRate[1]) ||
            /\p{Nd}/u.test(groupedRate[0])) &&
          !mathFunction.test(groupedRate[2])
        ) {
          return nok(next);
        }
        const denominator = denominatorStart.exec(tail);
        const description = denominator ?? descriptionStart.exec(tail);
        if (description) {
          const word = description[1];
          const rest = tail.slice(description[0].length);
          const openingEmphasis = /(?:\s|\()(\*{1,3}|_{1,3})$/u.exec(
            description[0].slice(0, -word.length)
          )?.[1];

          // A separate word after a number can start a price description in
          // any language. Keep recognizable math syntax and standalone units.
          if (openingEmphasis && rest.startsWith(openingEmphasis)) {
            return nok(next);
          }
          const unit = measurementUnit.test(word);
          const continuation = rest.trimStart();
          const unitFactor = unit && /^\p{L}(?=[_^])/u.test(continuation);
          const namedFunction =
            mathFunction.test(word) &&
            (!denominator || functionOperand.test(continuation));
          const symbolProduct =
            denominator &&
            /^\p{L}\p{M}*$/u.test(word) &&
            /^(?:\s+\p{L}\p{M}*)+\s*$/u.test(rest);
          if (
            namedFunction ||
            mathOperator.test(continuation) ||
            unitFactor ||
            symbolProduct
          ) {
            return ok(next);
          }
          if ((!unit && !denominator) || !/^[\s)\]]*$/u.test(rest)) {
            return nok(next);
          }
        }

        // An apparent closing dollar can start the next amount in a range or
        // list. A standalone unit followed by whitespace is ambiguous as well.
        const separator = /^[\s,.;:/\-–—−]*$/u.test(tail);
        const beforePrice = separator || (description && /\s$/u.test(body));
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
