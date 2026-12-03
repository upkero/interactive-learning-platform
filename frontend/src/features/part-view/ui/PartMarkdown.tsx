"use client";

import { createContext, useContext, useEffect, useRef } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkDirective from "remark-directive";
import rehypeSlug from "rehype-slug";
import { remarkGraspDirectives } from "../lib/remark-grasp-directives";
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

const components = {
  "grasp-widget": function MarkdownWidget({ "data-key": key }: DirectiveProps) {
    const { widgets, images, renderWidgetActions, partId } = usePartMarkdown();
    const widget = Object.hasOwn(widgets, key) ? widgets[key] : undefined;
    return widget ? (
      <WidgetBlock
        widget={widget}
        images={images}
        renderActions={renderWidgetActions}
        partId={partId}
      />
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

export function PartMarkdown(props: PartMarkdownProps) {
  const ref = useRef<HTMLDivElement>(null);
  const { markdown, onHeadings } = props;

  useEffect(() => {
    const headings = ref.current?.querySelectorAll<HTMLHeadingElement>(
      "h1[id], h2[id], h3[id], h4[id], h5[id], h6[id]"
    );
    onHeadings(
      Array.from(headings ?? [], (heading) => ({
        id: heading.id,
        title: heading.textContent,
      }))
    );
  }, [markdown, onHeadings]);

  return (
    <div ref={ref} className={styles.markdownContainer}>
      <PartMarkdownContext.Provider value={props}>
        <ReactMarkdown
          remarkPlugins={[remarkGfm, remarkDirective, remarkGraspDirectives]}
          rehypePlugins={[rehypeSlug]}
          components={components}
          skipHtml
        >
          {props.markdown}
        </ReactMarkdown>
      </PartMarkdownContext.Provider>
    </div>
  );
}
