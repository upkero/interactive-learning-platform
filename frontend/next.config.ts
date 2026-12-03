import path from "node:path";
import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

const withNextIntl = createNextIntlPlugin("./src/shared/i18n/request.ts");

const API_INTERNAL_URL =
  process.env.API_INTERNAL_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  outputFileTracingRoot: path.join(process.cwd(), ".."),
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
