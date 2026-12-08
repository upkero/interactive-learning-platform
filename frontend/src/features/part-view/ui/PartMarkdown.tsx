"use client";

import { createContext, useContext, useEffect, useRef } from "react";
import { useTranslations } from "next-intl";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkDirective from "remark-directive";
import rehypeSlug from "rehype-slug";
import rehypeKatex from "rehype-katex";
import rehypeHighlight from "rehype-highlight";
import { visit } from "unist-util-visit";
import type { Root } from "hast";
import {
  remarkGraspDirectives,
  type DirectiveReferences,
} from "../lib/remark-grasp-directives";
import { remarkPartMath } from "../lib/remark-part-math";
import { rehypePublishedHeadings } from "../lib/rehype-published-headings";
import { WidgetBlock } from "@/entities/widget";
import {
  PartImage,
  type ImageOut,
  type Quiz,
  type PartContentOut,
} from "@/entities/part";
import styles from "./PartMarkdown.module.css";

export type MarkdownHeading = { id: string; title: string };

interface PartMarkdownProps {
  markdown: string;
  widgets: NonNullable<PartContentOut["widgets"]>;
  images: Record<string, ImageOut>;
  quizzes: Quiz[];
  renderQuiz?: (quiz: Quiz) => React.ReactNode;
  renderWidgetActions?: (widgetId: string, partId: string) => React.ReactNode;
  partId: string;
  sections: NonNullable<PartContentOut["sections"]>;
  sourceUrl?: string | null;
  onHeadings: (headings: MarkdownHeading[]) => void;
}

const PartMarkdownContext = createContext<PartMarkdownProps | null>(null);

function usePartMarkdown() {
  const part = useContext(PartMarkdownContext);
  if (!part) throw new Error("Missing PartMarkdown context");
  return part;
}

interface DirectiveProps {
  "data-key": string;
}

function sourceHeading(Heading: "h1" | "h2" | "h3" | "h4" | "h5" | "h6") {
  return function MarkdownSourceHeading({
    id,
    children,
  }: {
    id?: string;
    children?: React.ReactNode;
  }) {
    const { sections, sourceUrl } = usePartMarkdown();
    const t = useTranslations("viewer");
    const section = sections.find(({ anchor }) => anchor === id);
    const url = sourceUrl && /^https?:\/\//i.test(sourceUrl) ? sourceUrl : null;
    const page = section?.page;
    const isPdf = url !== null && /\.pdf(?:[?#]|$)/i.test(url);
    const href =
      url && isPdf && page != null
        ? `${url.split("#", 1)[0]}#page=${String(page)}`
        : url;

    return (
      <>
        <Heading id={id} tabIndex={-1}>
          {children}
        </Heading>
        {section && href && (
          <a
            className={styles.sourceLink}
            href={href}
            target="_blank"
            rel="noopener noreferrer"
          >
            {isPdf && page != null
              ? t("sourcePage", { page })
              : t("sourceFile")}
          </a>
        )}
      </>
    );
  };
}

const components = {
  h1: sourceHeading("h2"),
  h2: sourceHeading("h2"),
  h3: sourceHeading("h3"),
  h4: sourceHeading("h4"),
  h5: sourceHeading("h5"),
  h6: sourceHeading("h6"),
  pre: function MarkdownCodeBlock({ children }) {
    const t = useTranslations("viewer");
    return (
      <pre tabIndex={0} aria-label={t("codeBlock")}>
        {children}
      </pre>
    );
  },
  table: function MarkdownTable({ children }) {
    const t = useTranslations("viewer");
    return (
      <div
        className={styles.tableScroll}
        tabIndex={0}
        role="region"
        aria-label={t("table")}
      >
        <table>{children}</table>
      </div>
    );
  },
  "grasp-widget": function MarkdownWidget({ "data-key": key }: DirectiveProps) {
    const { widgets, images, renderWidgetActions, partId } = usePartMarkdown();
    const widget = Object.hasOwn(widgets, key) ? widgets[key] : undefined;
    return widget ? (
      <div className={styles.widgetInsert}>
        <WidgetBlock
          widget={widget}
          images={images}
          renderActions={renderWidgetActions}
          partId={partId}
        />
      </div>
    ) : null;
  },
  "grasp-image": function MarkdownImage({ "data-key": key }: DirectiveProps) {
    const { images } = usePartMarkdown();
    return Object.hasOwn(images, key) ? (
      <PartImage image={images[key]} />
    ) : null;
  },
  "grasp-quiz": function MarkdownQuiz({ "data-key": key }: DirectiveProps) {
    const { quizzes, renderQuiz } = usePartMarkdown();
    const quiz = quizzes.find((item) => item.ref === key);
    return quiz ? renderQuiz?.(quiz) : null;
  },
} as Components;

function headingTitle(heading: HTMLHeadingElement) {
  if (!heading.querySelector(".katex, .katex-error"))
    return heading.textContent;

  // KaTeX renders both MathML and visual markup, so use the source in the TOC.
  const copy = heading.cloneNode(true) as HTMLHeadingElement;
  for (const formula of copy.querySelectorAll(".katex, .katex-error")) {
    const latex = formula.querySelector(
      'annotation[encoding="application/x-tex"]'
    );
    formula.replaceWith(`$${latex?.textContent ?? formula.textContent}$`);
  }
  return copy.textContent;
}

function rehypeFormulaFocus(label: string) {
  return (tree: Root) => {
    visit(tree, "element", (node) => {
      const classes = node.properties.className;
      if (!Array.isArray(classes) || !classes.includes("katex-display")) return;
      node.properties.tabIndex = 0;
      node.properties.role = "group";
      node.properties.ariaLabel = label;
    });
  };
}

export function PartMarkdown(props: PartMarkdownProps) {
  const ref = useRef<HTMLDivElement>(null);
  const t = useTranslations("viewer");
  const { markdown, onHeadings, widgets, images, quizzes } = props;
  const references: DirectiveReferences = {
    widget: (key) => Object.hasOwn(widgets, key),
    image: (key) => Object.hasOwn(images, key),
    quiz: (key) => quizzes.some(({ ref }) => ref === key),
  };

  useEffect(() => {
    const headings = ref.current?.querySelectorAll<HTMLHeadingElement>(
      "h1[id], h2[id], h3[id], h4[id], h5[id], h6[id]"
    );
    onHeadings(
      Array.from(headings ?? [], (heading) => ({
        id: heading.id,
        title: headingTitle(heading),
      }))
    );
  }, [markdown, onHeadings]);

  return (
    <div ref={ref} className={styles.markdownContainer}>
      <PartMarkdownContext.Provider value={props}>
        <ReactMarkdown
          remarkPlugins={[
            remarkGfm,
            remarkDirective,
            remarkPartMath,
            [remarkGraspDirectives, references],
          ]}
          rehypePlugins={[
            rehypeSlug,
            [rehypePublishedHeadings, references],
            [rehypeKatex, { trust: false }],
            [rehypeFormulaFocus, t("formula")],
            [rehypeHighlight, { plainText: ["plaintext", "text", "txt"] }],
          ]}
          components={components}
          skipHtml
        >
          {props.markdown}
        </ReactMarkdown>
      </PartMarkdownContext.Provider>
    </div>
  );
}
