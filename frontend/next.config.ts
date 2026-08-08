import { config as loadEnv } from "dotenv";
import { existsSync } from "fs";
import { resolve } from "path";

import type { NextConfig } from "next";

// `standalone` is for Docker/self-host only. Managed platforms (Vercel, Netlify)
// each have their own build adapter that expects the default Next.js output —
// setting `standalone` there changes the file layout their adapter reads and can
// break the build (Netlify's Next.js Runtime plugin explicitly expects this).
const isVercel = Boolean(process.env.VERCEL);
const isNetlify = process.env.NETLIFY === "true";
const isManagedPlatform = isVercel || isNetlify;

// Prefer repo-root `.env` (Docker / local), then `frontend/.env` (overrides).
// On a managed platform, skip file-based dotenv so dashboard env vars are never
// overwritten by `frontend/.env` (loadEnv(..., { override: true }) would replace
// API_BASE_URL).
if (!isManagedPlatform) {
  const cwd = process.cwd();
  const rootEnv = resolve(cwd, "..", ".env");
  const localEnv = resolve(cwd, ".env");
  if (existsSync(rootEnv)) {
    loadEnv({ path: rootEnv });
  }
  if (existsSync(localEnv)) {
    loadEnv({ path: localEnv, override: true });
  }
}

const nextConfig: NextConfig = {
  ...(!isManagedPlatform ? { output: "standalone" as const } : {}),
  async redirects() {
    return [{ source: "/jobs", destination: "/customer/jobs", permanent: false }];
  },
  images: {
    remotePatterns: [
      {
        protocol: "https",
        hostname: "images.unsplash.com",
        pathname: "/**",
      },
    ],
  },
};

// Sentry's build plugin (source map upload) only makes sense once an org/project
// is configured — until then, skip wrapping entirely so today's build is
// untouched. Runtime error capture (instrumentation.ts) works either way and is
// controlled purely by SENTRY_DSN / NEXT_PUBLIC_SENTRY_DSN.
const sentryConfigured = Boolean(process.env.SENTRY_ORG && process.env.SENTRY_PROJECT);

export default sentryConfigured
  ? // eslint-disable-next-line @typescript-eslint/no-require-imports
    (require("@sentry/nextjs").withSentryConfig(nextConfig, {
      org: process.env.SENTRY_ORG,
      project: process.env.SENTRY_PROJECT,
      silent: true,
      disableLogger: true,
    }) as NextConfig)
  : nextConfig;
