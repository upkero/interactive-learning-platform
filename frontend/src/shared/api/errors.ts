import type { components } from "./schema";

export type ServerErrorCode = components["schemas"]["ErrorCode"];
export type ErrorResponse = components["schemas"]["ErrorResponse"];

// Client-side error codes that don't come from the server
export type ClientErrorCode =
  "network_error" | "unknown_error" | ServerErrorCode;

type ErrorDetails = Omit<ErrorResponse, "detail" | "error_code">;

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: ClientErrorCode = "unknown_error",
    public readonly detail?: ErrorResponse["detail"],
    public readonly details?: ErrorDetails
  ) {
    super(typeof detail === "string" ? detail : "API Error");
    this.name = "ApiError";
  }

  static fromPayload(status: number, payload: unknown): ApiError {
    if (
      typeof payload === "object" &&
      payload !== null &&
      "error_code" in payload &&
      typeof payload.error_code === "string"
    ) {
      const { error_code, detail, ...fields } = payload as ErrorResponse;
      return new ApiError(status, error_code, detail, fields);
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
