"use client";

import { useTranslations } from "next-intl";
import { useId, useState, useCallback } from "react";
import type { NumericQuiz } from "../model";
import styles from "./NumericInput.module.css";

interface NumericInputProps {
  quiz: NumericQuiz;
  value: number | null;
  onChange: (value: number | null) => void;
  disabled?: boolean;
  error?: string;
}

export function NumericInput({
  quiz,
  value,
  onChange,
  disabled,
  error,
}: NumericInputProps) {
  const t = useTranslations("quiz");
  const promptId = useId();
  const errorId = `${promptId}-error`;
  const [inputValue, setInputValue] = useState(
    value === null ? "" : String(value).replace(".", ",")
  );

  const handleChange = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      if (disabled) return;
      const raw = e.target.value;
      setInputValue(raw);
      const normalized = raw.trim().replace(",", ".");
      const num = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(normalized)
        ? Number(normalized)
        : NaN;
      onChange(Number.isFinite(num) ? num : null);
    },
    [disabled, onChange]
  );

  const handleBlur = useCallback(() => {
    if (disabled) return;
    if (inputValue === "" || inputValue === "-") {
      setInputValue("");
      onChange(null);
    }
  }, [disabled, inputValue, onChange]);

  return (
    <fieldset className={`${styles.fieldset} ${error ? styles.hasError : ""}`}>
      <legend className={styles.legend} id={promptId}>
        {quiz.prompt}
        {quiz.unit && <span className={styles.unit}>{quiz.unit}</span>}
      </legend>
      <input
        type="text"
        inputMode="decimal"
        className={styles.input}
        value={inputValue}
        onChange={handleChange}
        onBlur={handleBlur}
        disabled={disabled}
        placeholder={t("numericPlaceholder")}
        aria-labelledby={promptId}
        aria-describedby={error ? errorId : undefined}
        aria-invalid={!!error}
      />
      {error && (
        <p id={errorId} className={styles.error} role="alert">
          {error}
        </p>
      )}
    </fieldset>
  );
}
