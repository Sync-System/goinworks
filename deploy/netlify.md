# Deploy the frontend (Next.js) to Netlify

The backend deploys separately to **Vercel** (`deploy/vercel.md`) — this doc is
only for the Next.js app in `frontend/`.

## 1. Create the site

- **Add new site → Import an existing project** → pick this repo.
- **Base directory:** `frontend`
- Netlify auto-detects Next.js and uses `@netlify/plugin-nextjs` (declared in
  `frontend/netlify.toml`) to build it — this handles SSR, Route Handlers
  (`/api/auth/*`, `/api/platform/*`), and Middleware the same way they work
  locally and in Docker.
- If Netlify doesn't pick up `frontend/netlify.toml` automatically, set **Base
  directory** to `frontend` explicitly in **Site settings → Build & deploy**.

Don't set **Publish directory** manually — the Next.js Runtime plugin manages
build output itself.

## 2. Set environment variables

**Site settings → Environment variables.** Required:

| Variable | Value | Notes |
|---|---|---|
| `API_BASE_URL` | `https://<your-backend>.vercel.app` | **Required — no default.** Server-side only; the browser never sees this (it calls `/api/platform/*` on this same Netlify site, which proxies to the backend using this URL). No trailing slash. |
| `NEXT_PUBLIC_APP_URL` | `https://<your-site>.netlify.app` | Public URL of this site (browser-visible). |

Optional:

| Variable | Value | Notes |
|---|---|---|
| `NEXT_PUBLIC_SENTRY_DSN` | your Sentry DSN | Activates browser error tracking (no-op if unset). |
| `SENTRY_DSN` | your Sentry DSN | Activates server/edge error tracking (no-op if unset). |

Set these for both **Production** and **Deploy previews** as appropriate — a
preview deploy with no `API_BASE_URL` will fail every API call.

## 3. Point the backend's CORS at this site

Back in the Vercel backend project, set `CORS_ORIGINS` to this site's exact
origin (e.g. `https://your-site.netlify.app`) — see `deploy/vercel.md`. Without
this, the browser will block every request with a CORS error even though the
BFF proxy itself doesn't hit CORS (`/api/platform/*` runs server-side); CORS
still applies to any direct browser calls if you ever add one.

## 4. Deploy

Push to the branch Netlify is tracking, or trigger a deploy from the dashboard.
Verify:

```bash
curl https://<your-site>.netlify.app/api/health
```

Then log in through the UI — this exercises the full path: browser → Netlify
Route Handler → `API_BASE_URL` (Vercel backend) → Neon.

## Notes

- **`output: "standalone"` is skipped automatically on Netlify** (detected via
  `process.env.NETLIFY`) — `next.config.ts` only uses it for the Docker image.
  Don't re-add it; it changes the build output layout the Next.js Runtime plugin
  expects.
- The session cookie (`giw_token`) is `httpOnly` + `secure` in production
  (Next.js sets `NODE_ENV=production` during `next build` regardless of host) —
  no Netlify-specific cookie config needed.
