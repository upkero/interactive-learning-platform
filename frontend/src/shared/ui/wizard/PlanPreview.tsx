"use client";

import { useLayoutEffect, useRef } from "react";
import type { components } from "@/shared/api/schema";
import { PartCover } from "./PartCover";
import styles from "./PlanPreview.module.css";

type PlannedPart = components["schemas"]["PlannedPartOut"];

export function PlanPreview({
  title,
  parts,
}: {
  title: string;
  parts?: PlannedPart[];
}) {
  const listRef = useRef<HTMLOListElement>(null);
  const previous = useRef(new Map<string, number>());

  useLayoutEffect(() => {
    const list = listRef.current;
    if (!list) return;
    const style = getComputedStyle(list);
    const duration = Number.parseFloat(
      style.getPropertyValue("--g-wizard-motion")
    );
    const easing = style.getPropertyValue("--g-easing").trim();
    const listTop = list.getBoundingClientRect().top;
    const positions = new Map<string, number>();
    const animations: Animation[] = [];
    for (const row of list.querySelectorAll<HTMLLIElement>("[data-part-key]")) {
      const key = row.dataset.partKey ?? "";
      const offset = row.getBoundingClientRect().top - listTop;
      positions.set(key, offset);
      if (!duration || typeof row.animate !== "function") continue;

      const oldOffset = previous.current.get(key);
      if (oldOffset === offset) continue;
      animations.push(
        row.animate(
          oldOffset === undefined
            ? [
                { opacity: 0, transform: "translateY(var(--g-space-2))" },
                { opacity: 1, transform: "none" },
              ]
            : [
                { transform: `translateY(${String(oldOffset - offset)}px)` },
                { transform: "none" },
              ],
          { duration, easing }
        )
      );
    }
    previous.current = positions;
    return () => {
      animations.forEach((animation) => {
        animation.cancel();
      });
    };
  }, [parts]);

  if (!parts?.length) return null;

  const occurrences = new Map<string, number>();
  return (
    <div className={styles.preview}>
      <h3 className={styles.title}>{title}</h3>
      <ol ref={listRef} className={styles.parts}>
        {parts.map((part) => {
          // The plan has no part ID. Keep matching titles stable across index changes.
          const occurrence = (occurrences.get(part.title) ?? 0) + 1;
          occurrences.set(part.title, occurrence);
          const key = JSON.stringify([part.title, occurrence]);
          return (
            <li className={styles.part} key={key} data-part-key={key}>
              <PartCover index={part.index} />
              <span>{part.title}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
