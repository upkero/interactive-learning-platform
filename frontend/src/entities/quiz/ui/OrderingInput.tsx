"use client";

import { useTranslations } from "next-intl";
import { useId, useLayoutEffect, useRef, useState } from "react";
import {
  DndContext,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  DragEndEvent,
} from "@dnd-kit/core";
import {
  arrayMove,
  SortableContext,
  sortableKeyboardCoordinates,
  verticalListSortingStrategy,
  useSortable,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import type { OrderingQuiz } from "../model";
import styles from "./OrderingInput.module.css";

interface OrderingInputProps {
  quiz: OrderingQuiz;
  value: string[];
  onChange: (value: string[]) => void;
  disabled?: boolean;
  error?: string;
}

interface SortableItemProps {
  item: { id: string; text: string };
  index: number;
  disabled?: boolean;
  last: boolean;
  move: (offset: number, control: HTMLButtonElement) => void;
}

function SortableItem({
  item,
  index,
  disabled,
  last,
  move,
}: SortableItemProps) {
  const t = useTranslations("quiz");
  const textId = useId();
  const {
    attributes,
    listeners,
    setNodeRef,
    setActivatorNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({ id: item.id, disabled });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.5 : 1,
  };

  return (
    <li
      ref={setNodeRef}
      style={style}
      className={`${styles.item} ${isDragging ? styles.dragging : ""} ${disabled ? styles.disabled : ""}`}
    >
      <div className={styles.itemContent}>
        <button
          type="button"
          ref={setActivatorNodeRef}
          className={styles.dragHandle}
          {...attributes}
          {...listeners}
          disabled={disabled}
          aria-label={t("reorderItem", { item: item.text })}
        >
          ⋮⋮
        </button>
        <span
          className={`${styles.itemNumber} ${index < 9 ? styles.singleDigit : ""}`}
          aria-hidden="true"
        >
          {index + 1}
        </span>
        <span id={textId} className={styles.itemText}>{item.text}</span>
      </div>
      <div className={styles.actions}>
        <button
          type="button"
          className={`${styles.moveBtn} ${styles.moveUp}`}
          onClick={(event) => {
            move(-1, event.currentTarget);
          }}
          aria-disabled={index === 0}
          aria-label={t("moveUp")}
          aria-describedby={textId}
        >
          ↑
        </button>
        <button
          type="button"
          className={`${styles.moveBtn} ${styles.moveDown}`}
          onClick={(event) => {
            move(1, event.currentTarget);
          }}
          aria-disabled={last}
          aria-label={t("moveDown")}
          aria-describedby={textId}
        >
          ↓
        </button>
      </div>
    </li>
  );
}

export function OrderingInput({
  quiz,
  value,
  onChange,
  disabled,
  error,
}: OrderingInputProps) {
  const t = useTranslations("quiz");
  const errorId = useId();
  const [announcement, setAnnouncement] = useState("");
  const focusedControl = useRef<HTMLButtonElement>(null);
  const sensors = useSensors(
    useSensor(PointerSensor),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
    })
  );

  useLayoutEffect(() => {
    focusedControl.current?.focus();
    focusedControl.current = null;
  }, [value]);

  function moveItem(from: number, to: number): boolean {
    if (disabled || from < 0 || to < 0 || to >= value.length || from === to) {
      return false;
    }
    onChange(arrayMove(value, from, to));
    return true;
  }

  function handleDragEnd({ active, over }: DragEndEvent) {
    if (!over) return;
    moveItem(
      value.findIndex((id) => id === active.id),
      value.findIndex((id) => id === over.id)
    );
  }

  const sortedItems = value
    .map((id) => quiz.items.find((i) => i.id === id))
    .filter((item): item is { id: string; text: string } => Boolean(item));

  return (
    <fieldset
      className={`${styles.fieldset} ${error ? styles.hasError : ""}`}
      disabled={disabled}
      aria-describedby={error ? errorId : undefined}
    >
      <legend className={styles.legend}>{quiz.prompt}</legend>
      <DndContext
        sensors={sensors}
        collisionDetection={closestCenter}
        onDragEnd={handleDragEnd}
        accessibility={{
          screenReaderInstructions: { draggable: t("dragInstructions") },
          announcements: {
            onDragStart: ({ active }) =>
              t("dragStarted", {
                item: quiz.items.find(({ id }) => id === active.id)?.text ?? "",
              }),
            onDragOver: ({ over }) =>
              over ? t("dragPosition", { position: value.indexOf(String(over.id)) + 1 }) : undefined,
            onDragEnd: ({ active, over }) =>
              over
                ? t("itemMoved", {
                    item: quiz.items.find(({ id }) => id === active.id)?.text ?? "",
                    position: value.indexOf(String(over.id)) + 1,
                  })
                : t("dragCancelled"),
            onDragCancel: () => t("dragCancelled"),
          },
        }}
      >
        <SortableContext
          items={sortedItems.map((item) => item.id)}
          strategy={verticalListSortingStrategy}
        >
          <ol
            className={styles.list}
            role="list"
            aria-label={t("optionsLabel")}
          >
            {sortedItems.map((item, index) => (
              <SortableItem
                key={item.id}
                item={item}
                index={index}
                disabled={disabled}
                last={index === sortedItems.length - 1}
                move={(offset, control) => {
                  const target = index + offset;
                  if (moveItem(index, target)) {
                    focusedControl.current =
                      document.activeElement === control ? control : null;
                    setAnnouncement(t("itemMoved", {
                      item: item.text,
                      position: target + 1,
                    }));
                  }
                }}
              />
            ))}
          </ol>
        </SortableContext>
      </DndContext>
      <div role="status" className="sr-only">{announcement}</div>
      {error && (
        <p id={errorId} className={styles.error} role="alert">
          {error}
        </p>
      )}
    </fieldset>
  );
}
