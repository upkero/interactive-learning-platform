import { describe, it, expect, vi, beforeEach } from "vitest";
import { unwrap, ApiError, isApiError } from "../errors";

describe("unwrap", () => {
  const createMockResponse = (
    ok: boolean,
    status: number,
    data: unknown = null,
    error?: unknown
  ) => {
    const response = new Response(JSON.stringify(data), {
      status,
      statusText: ok ? "OK" : "Error",
    });
    return {
      data,
      response,
      error,
    };
  };

  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("returns data on 2xx response", async () => {
    const promise = Promise.resolve(
      createMockResponse(true, 200, { id: "1", name: "Test" })
    );
    const result = await unwrap(promise);
    expect(result).toEqual({ id: "1", name: "Test" });
  });

  it("throws ApiError with error_code on 4xx response with body", async () => {
    const promise = Promise.resolve(
      createMockResponse(false, 401, null, {
        error_code: "invalid_credentials",
        detail: "Invalid email or password",
      })
    );

    await expect(unwrap(promise)).rejects.toThrow(ApiError);
    await expect(unwrap(promise)).rejects.toMatchObject({
      status: 401,
      code: "invalid_credentials",
    });
  });

  it("throws ApiError with unknown_error on 5xx response without body", async () => {
    const promise = Promise.resolve(createMockResponse(false, 500, null));

    await expect(unwrap(promise)).rejects.toThrow(ApiError);
    await expect(unwrap(promise)).rejects.toMatchObject({
      status: 500,
      code: "unknown_error",
    });
  });

  it("throws ApiError with unknown_error on 2xx with null data", async () => {
    const promise = Promise.resolve(createMockResponse(true, 200, null));

    await expect(unwrap(promise)).rejects.toThrow(ApiError);
    await expect(unwrap(promise)).rejects.toMatchObject({
      status: 200,
      code: "unknown_error",
    });
  });

  it("throws ApiError with server error code on 4xx with payload", async () => {
    const payload = {
      detail: "Quota exceeded",
      error_code: "quota_exceeded",
      available: 2,
      requested: 3,
    };
    const promise = Promise.resolve(
      createMockResponse(false, 402, null, payload)
    );

    await expect(unwrap(promise)).rejects.toMatchObject({
      status: 402,
      code: "quota_exceeded",
      message: "Quota exceeded",
      detail: payload.detail,
      details: { available: 2, requested: 3 },
    });
  });

  it("preserves structured validation detail", async () => {
    const detail = [
      { loc: ["body", "email"], msg: "Invalid email", type: "value_error" },
    ];
    await expect(
      unwrap(
        Promise.resolve(
          createMockResponse(false, 422, null, {
            detail,
            error_code: "request_validation_error",
          })
        )
      )
    ).rejects.toMatchObject({
      status: 422,
      code: "request_validation_error",
      detail,
    });
  });
});

describe("isApiError", () => {
  it("returns true for ApiError instances", () => {
    expect(isApiError(new ApiError(401, "invalid_credentials"))).toBe(true);
  });

  it("returns false for regular Errors", () => {
    expect(isApiError(new Error("regular error"))).toBe(false);
  });

  it("returns false for TypeError", () => {
    expect(isApiError(new TypeError("network error"))).toBe(false);
  });

  it("returns false for plain objects", () => {
    expect(isApiError({ status: 401, code: "invalid_credentials" })).toBe(
      false
    );
  });

  it("returns false for null/undefined", () => {
    expect(isApiError(null)).toBe(false);
    expect(isApiError(undefined)).toBe(false);
  });
});
