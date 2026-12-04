import { expect, it } from "vitest";
import { unwrap } from "../errors";

it("preserves the API error code after the HTTP client consumes the response body", async () => {
  const response = Response.json(
    { error_code: "quota_exceeded", detail: "Quota changed" },
    { status: 402 }
  );
  const error: unknown = await response.json();

  await expect(
    unwrap(Promise.resolve({ response, error }))
  ).rejects.toMatchObject({
    status: 402,
    code: "quota_exceeded",
  });
});
