import * as Sentry from "@sentry/nextjs";

// Falsy DSN (the default) disables the SDK — safe no-op until SENTRY_DSN is set.
Sentry.init({
  dsn: process.env.SENTRY_DSN,
  environment: process.env.NODE_ENV,
  tracesSampleRate: 0.1,
});
