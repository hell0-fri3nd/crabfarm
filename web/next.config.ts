import type { NextConfig } from "next";

import { parseRootEnv } from "./lib/root-env";
import { DETECTION_SOCKET_PATH } from "./lib/routes";

const { API_URL, API_PREFIX, WEB_ORIGIN } = parseRootEnv();

const nextConfig: NextConfig = {
  /* config options here */
  output: "standalone",
  // next dev refuses every host but localhost, so the LAN address in WEB_ORIGIN must be allowed to open it
  allowedDevOrigins: WEB_ORIGIN ? [new URL(WEB_ORIGIN).hostname] : [],
  experimental: {
    agentFeedback: true,
  },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  // Route Handlers can't upgrade to a WebSocket; a rewrite to an external URL proxies the upgrade (ADR-0003)
  rewrites: async () => ({
    beforeFiles: [{ source: DETECTION_SOCKET_PATH, destination: `${API_URL}${API_PREFIX}/detections/ws` }],
    afterFiles: [],
    fallback: [],
  }),
};

export default nextConfig;
