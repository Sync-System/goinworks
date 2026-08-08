import * as Sentry from "@sentry/nextjs";

// Falsy DSN (the default — nothing set in .env) disables the SDK entirely, so this
// file is a safe no-op until SENTRY_DSN is configured.
Sentry.init({
  dsn: process.env.SENTRY_DSN,
  environment: process.env.NODE_ENV,
  tracesSampleRate: 0.1,
});
