import { isApiError } from "@/shared/api";

export function isTerminalLoadError(error: unknown) {
  return (
    isApiError(error) &&
    error.status >= 400 &&
    error.status < 500 &&
    error.status !== 429
  );
}
