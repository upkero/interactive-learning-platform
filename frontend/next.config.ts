import path from "node:path";
import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";
import { getWidgetPreviewOrigin } from "./src/entities/widget/preview-config";

const withNextIntl = createNextIntlPlugin("./src/shared/i18n/request.ts");

const API_INTERNAL_URL =
  process.env.API_INTERNAL_URL ?? "http://localhost:8000";
const widgetPreviewOrigin = getWidgetPreviewOrigin();

const nextConfig: NextConfig = {
  output: "standalone",
  outputFileTracingRoot: path.join(process.cwd(), ".."),
  experimental: {
    // External API rewrites buffer the 50 MiB upload plus multipart overhead.
    middlewareClientMaxBodySize: "55mb",
  },
  ...(widgetPreviewOrigin && {
    // The CSP of the original document also governs client-side navigation to a viewer.
    async headers() {
      return [
        {
          source: "/:path*",
          headers: [
            {
              key: "Content-Security-Policy",
              value: `frame-src ${widgetPreviewOrigin}`,
            },
          ],
        },
      ];
    },
  }),
  async rewrites() {
    return {
      fallback: [
        {
          source: "/api/:path*",
          destination: `${API_INTERNAL_URL}/api/:path*`,
        },
      ],
    };
  },
};

export default withNextIntl(nextConfig);
