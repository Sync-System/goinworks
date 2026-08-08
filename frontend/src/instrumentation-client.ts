import * as Sentry from "@sentry/nextjs";

// Falsy DSN (the default — nothing set) disables the SDK entirely, so this file is
// a safe no-op until NEXT_PUBLIC_SENTRY_DSN is configured. Must stay NEXT_PUBLIC_*
// since this code ships to the browser.
Sentry.init({
  dsn: process.env.NEXT_PUBLIC_SENTRY_DSN,
  tracesSampleRate: 0.1,
});
