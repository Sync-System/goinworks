import "server-only";

/**
 * FastAPI origin for Node only (Route Handlers + `api-server`). Set `API_BASE_URL`
 * wherever this app runs (Netlify env vars, local `.env`) — not `NEXT_PUBLIC_*`, so
 * the backend URL stays off the client. Browsers call `/api/platform/*` and
 * `/api/auth/*` instead (`api-browser.ts`).
 *
 * The backend deploys separately (Vercel) — there is no same-project default to
 * fall back to, so `API_BASE_URL` must be set explicitly in every non-local
 * environment (e.g. `https://<your-backend>.vercel.app`).
 */
export function apiInternalBase(): string {
  const fromEnv = process.env.API_BASE_URL?.trim() || process.env.API_INTERNAL_URL?.trim();
  if (fromEnv) return fromEnv.replace(/\/$/, "");
  return "http://127.0.0.1:8000";
}
