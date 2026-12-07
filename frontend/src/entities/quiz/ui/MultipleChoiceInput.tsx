"use client";

import { useId } from "react";
import type { ChoiceQuiz } from "../model";
import styles from "./MultipleChoiceInput.module.css";

interface MultipleChoiceInputProps {
  quiz: ChoiceQuiz;
  value: string[];
  onChange: (value: string[]) => void;
  disabled?: boolean;
  error?: string;
}

export function MultipleChoiceInput({
  quiz,
  value,
  onChange,
  disabled,
  error,
}: MultipleChoiceInputProps) {
  const groupId = useId();
  const errorId = `${groupId}-error`;

  const handleToggle = (optionId: string) => {
    if (disabled) return;
    const next = value.includes(optionId)
      ? value.filter((id) => id !== optionId)
      : [...value, optionId];
    onChange(next);
  };

  return (
    <fieldset
      className={`${styles.fieldset} ${error ? styles.hasError : ""}`}
      aria-describedby={error ? errorId : undefined}
    >
      <legend className={styles.legend}>{quiz.prompt}</legend>
      <div className={styles.options}>
        {quiz.options.map((option) => (
          <label
            key={option.id}
            className={`${styles.option} ${value.includes(option.id) ? styles.selected : ""}`}
          >
            <input
              type="checkbox"
              name={groupId}
              value={option.id}
              checked={value.includes(option.id)}
              onChange={() => {
                if (!disabled) handleToggle(option.id);
              }}
              disabled={disabled}
              className={styles.checkbox}
            />
            <span className={styles.optionText}>{option.text}</span>
          </label>
        ))}
      </div>
      {error && (
        <p id={errorId} className={styles.error} role="alert">
          {error}
        </p>
      )}
    </fieldset>
  );
}
