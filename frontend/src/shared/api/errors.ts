import type { components } from "./schema";

export type ServerErrorCode = components["schemas"]["ErrorCode"];
export type ErrorResponse = components["schemas"]["ErrorResponse"];

// Client-side error codes that don't come from the server
export type ClientErrorCode =
  "network_error" | "unknown_error" | ServerErrorCode;

export class ApiError extends Error {
  public readonly status: number;
  public readonly code: ClientErrorCode;
  public readonly details?: Record<string, unknown>;

  constructor(
    status: number,
    code: ClientErrorCode = "unknown_error",
    message = "API Error",
    details?: Record<string, unknown>
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }

  static fromPayload(status: number, payload: unknown): ApiError {
    if (
      typeof payload === "object" &&
      payload !== null &&
      "error_code" in payload &&
      typeof payload.error_code === "string"
    ) {
      const typed = payload as ErrorResponse;
      return new ApiError(
        status,
        typed.error_code,
        typeof typed.detail === "string" ? typed.detail : undefined
      );
    }
    return new ApiError(status, "unknown_error");
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

/**
 * Unwraps the response from openapi-fetch, throwing an ApiError on non-2xx responses.
 * Transport failures are mapped to network_error by the client.
 * 5xx responses without a valid error body get code 'unknown_error'.
 *
 * Accepts the openapi-fetch response union type which has optional data/error.
 */
export async function unwrap<T>(
  promise: Promise<{ data?: T | null; response: Response; error?: unknown }>
): Promise<T> {
  try {
    const { data, response, error } = await promise;
    if (!response.ok) {
      if (isApiError(error)) throw error;
      throw ApiError.fromPayload(response.status, error);
    }
    if (data === undefined || data === null) {
      // 2xx with null/undefined data - treat as error
      throw new ApiError(response.status, "unknown_error", "Empty response");
    }
    return data;
  } catch (err) {
    if (isApiError(err)) {
      throw err;
    }
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(
      0,
      "unknown_error",
      err instanceof Error ? err.message : undefined
    );
  }
}
