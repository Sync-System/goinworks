import * as Sentry from "@sentry/nextjs";

export async function register() {
  if (process.env.NEXT_RUNTIME === "nodejs") {
    await import("./sentry.server.config");
  }
  if (process.env.NEXT_RUNTIME === "edge") {
    await import("./sentry.edge.config");
  }
}

// A no-op call when the SDK is disabled (no SENTRY_DSN) — safe by default.
export const onRequestError = Sentry.captureRequestError;
