// @vitest-environment node
import { describe, expect, it } from "vitest";
import { NextRequest } from "next/server";
import middleware from "../middleware";

describe("locale middleware", () => {
  it.each(["", "grasp_session=expired", "xgrasp_session=1"])(
    "passes a localized route to the application with Cookie: %s",
    (cookie) => {
      const response = middleware(
        new NextRequest("https://app.example/en/materials?filter=shared", {
          headers: { cookie },
        })
      );
      expect(response.status).toBe(200);
      expect(response.headers.has("location")).toBe(false);
    }
  );

  it("redirects an unprefixed route to its locale and preserves its search", () => {
    const response = middleware(
      new NextRequest("https://app.example/materials?filter=shared", {
        headers: { "accept-language": "en" },
      })
    );
    expect(response.headers.get("location")).toBe(
      "https://app.example/en/materials?filter=shared"
    );
  });
});
