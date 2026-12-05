"use client";

import { Button } from "@grasp/primitives/ui";
import { useTranslations } from "next-intl";
import { useRouter, useSearchParams } from "@/shared/i18n/navigation-client";
import { type SyntheticEvent, useId, useState } from "react";
import { useLogin, useRegister } from "../api";
import { sanitizeNextUrl } from "../model/sanitizeNext";
import { authCredentialsSchema, registerSchema } from "../model/schemas";
import { isApiError, useApiErrorMessage } from "@/shared/api";
import styles from "./LoginForm.module.css";

type AuthField = "email" | "password" | "display_name";

export function LoginForm({ mode = "login" }: { mode?: "login" | "register" }) {
  const t = useTranslations("auth");
  const router = useRouter();
  const searchParams = useSearchParams();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const fieldId = useId();
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<AuthField, string>>
  >({});

  const loginMutation = useLogin();
  const registerMutation = useRegister();

  const mutation = mode === "login" ? loginMutation : registerMutation;

  const handleSubmit = (e: SyntheticEvent<HTMLFormElement>) => {
    e.preventDefault();
    mutation.reset();

    const schema = mode === "login" ? authCredentialsSchema : registerSchema;
    const parsed = schema.safeParse(
      mode === "login"
        ? { email, password }
        : { email, password, display_name: displayName || undefined }
    );

    if (!parsed.success) {
      const errors: Partial<Record<AuthField, string>> = {};
      for (const { path, message } of parsed.error.issues) {
        const field = path[0];
        if (field === "email" || field === "password" || field === "display_name") {
          errors[field] ??= t(message);
        }
      }
      setFieldErrors(errors);
      return;
    }

    setFieldErrors({});
    mutation.mutate(parsed.data);
  };

  const apiError = useApiErrorMessage(mutation.error);
  const emailTaken =
    isApiError(mutation.error) && mutation.error.code === "email_taken";
  const emailError = fieldErrors.email ?? (emailTaken ? apiError : undefined);

  function clearFieldError(field: AuthField) {
    setFieldErrors((previous) => ({ ...previous, [field]: undefined }));
    if (mutation.isError) mutation.reset();
  }

  return (
    <form onSubmit={handleSubmit} className={styles.form} noValidate>
      <h1 className={styles.title}>
        {mode === "login" ? t("loginTitle") : t("registerTitle")}
      </h1>

      {mutation.isError && !emailTaken && (
        <div role="alert" className={styles.error}>
          {apiError}
        </div>
      )}

      <div className={styles.field}>
        <label htmlFor={`${fieldId}-email`} className={styles.label}>
          {t("emailLabel")}
        </label>
        <input
          id={`${fieldId}-email`}
          name="email"
          type="email"
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
            clearFieldError("email");
          }}
          required
          autoComplete="email"
          className={styles.input}
          disabled={mutation.isPending}
          aria-invalid={Boolean(emailError)}
          aria-describedby={emailError ? `${fieldId}-email-error` : undefined}
        />
        {emailError && (
          <div id={`${fieldId}-email-error`} role="alert" className={styles.error}>
            {emailError}
          </div>
        )}
      </div>

      <div className={styles.field}>
        <label htmlFor={`${fieldId}-password`} className={styles.label}>
          {t("passwordLabel")}
        </label>
        <input
          id={`${fieldId}-password`}
          name="password"
          type="password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
            clearFieldError("password");
          }}
          required
          minLength={8}
          autoComplete={mode === "login" ? "current-password" : "new-password"}
          className={styles.input}
          disabled={mutation.isPending}
          aria-invalid={Boolean(fieldErrors.password)}
          aria-describedby={
            fieldErrors.password ? `${fieldId}-password-error` : undefined
          }
        />
        {fieldErrors.password && (
          <div id={`${fieldId}-password-error`} role="alert" className={styles.error}>
            {fieldErrors.password}
          </div>
        )}
      </div>

      {mode === "register" && (
        <div className={styles.field}>
          <label htmlFor={`${fieldId}-display-name`} className={styles.label}>
            {t("displayNameLabel")}
          </label>
          <input
            id={`${fieldId}-display-name`}
            name="display_name"
            type="text"
            value={displayName}
            onChange={(e) => {
              setDisplayName(e.target.value);
              clearFieldError("display_name");
            }}
            maxLength={100}
            autoComplete="name"
            className={styles.input}
            disabled={mutation.isPending}
            aria-invalid={Boolean(fieldErrors.display_name)}
            aria-describedby={
              fieldErrors.display_name ? `${fieldId}-display-name-error` : undefined
            }
          />
          {fieldErrors.display_name && (
            <div id={`${fieldId}-display-name-error`} role="alert" className={styles.error}>
              {fieldErrors.display_name}
            </div>
          )}
        </div>
      )}

      <Button
        type="submit"
        disabled={mutation.isPending}
        aria-busy={mutation.isPending}
        className={styles.submit}
        label={mode === "login" ? t("loginButton") : t("registerButton")}
      />

      <p className={styles.switch}>
        {mode === "login" ? t("noAccount") : t("hasAccount")}{" "}
        <button
          type="button"
          onClick={() => {
            const nextUrl = sanitizeNextUrl(searchParams.get("next"));
            router.replace(
              mode === "login"
                ? `/register?next=${encodeURIComponent(nextUrl)}`
                : `/login?next=${encodeURIComponent(nextUrl)}`
            );
          }}
          className={styles.switchLink}
        >
          {mode === "login" ? t("registerButton") : t("loginButton")}
        </button>
      </p>
    </form>
  );
}
