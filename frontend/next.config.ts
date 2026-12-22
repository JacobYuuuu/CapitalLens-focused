import type { NextConfig } from "next";

// The browser talks to /api/* on the same origin; Next proxies to FastAPI. This avoids CORS
// and keeps the backend URL server-side (API_URL, default http://localhost:8000).
const apiUrl = process.env.API_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  output: "standalone",
  devIndicators: false,
  experimental: {
    // Heavier requests (PDF and Excel reports, the AI report) can take well over 30 s on a small
    // shared server such as the free public demo; allow 2 minutes before the /api proxy gives up.
    proxyTimeout: 120_000,
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
