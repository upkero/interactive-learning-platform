import createClient from "openapi-fetch";
import { apiOrigin } from "@/shared/config/env";
import { localeFromPath } from "@/shared/i18n/config";
import { ApiError } from "./errors";
import type { paths } from "./schema";

export const apiClient = createClient<paths>({
  baseUrl: apiOrigin,
  credentials: "include",
  async fetch(request) {
    try {
      return await globalThis.fetch(request);
    } catch (error) {
      if (request.signal.aborted) throw error;
      throw new ApiError(0, "network_error");
    }
  },
});

apiClient.use({
  onRequest({ request }) {
    const pathname =
      typeof window === "undefined" ? "/" : window.location.pathname;
    request.headers.set("Accept-Language", localeFromPath(pathname));
    return request;
  },
});
