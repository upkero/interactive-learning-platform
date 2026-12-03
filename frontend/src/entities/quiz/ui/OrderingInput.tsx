"use client";

import { useTranslations } from "next-intl";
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
  move: (offset: number) => void;
}

function SortableItem({
  item,
  index,
  disabled,
  last,
  move,
}: SortableItemProps) {
  const t = useTranslations("quiz");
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
        >
          {index + 1}
        </span>
        <span className={styles.itemText}>{item.text}</span>
      </div>
      <div className={styles.actions}>
        <button
          type="button"
          className={`${styles.moveBtn} ${styles.moveUp}`}
          onClick={() => {
            move(-1);
          }}
          disabled={disabled || index === 0}
          aria-label={t("moveUp")}
        >
          ↑
        </button>
        <button
          type="button"
          className={`${styles.moveBtn} ${styles.moveDown}`}
          onClick={() => {
            move(1);
          }}
          disabled={disabled || last}
          aria-label={t("moveDown")}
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
  const sensors = useSensors(
    useSensor(PointerSensor),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
    })
  );

  function moveItem(from: number, to: number) {
    if (!disabled && from >= 0 && to >= 0 && to < value.length && from !== to) {
      onChange(arrayMove(value, from, to));
    }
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
    >
      <legend className={styles.legend}>{quiz.prompt}</legend>
      <DndContext
        sensors={sensors}
        collisionDetection={closestCenter}
        onDragEnd={handleDragEnd}
      >
        <SortableContext
          items={sortedItems.map((item) => item.id)}
          strategy={verticalListSortingStrategy}
        >
          <ul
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
                move={(offset) => {
                  moveItem(index, index + offset);
                }}
              />
            ))}
          </ul>
        </SortableContext>
      </DndContext>
      {error && (
        <p className={styles.error} role="alert">
          {error}
        </p>
      )}
    </fieldset>
  );
}
