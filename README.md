# GO In Works

Live-bidding marketplace: **customers** post jobs, **workers** bid with their own price, **customers** accept one offer. **10% platform fee** is recorded when a bid is accepted (debited from the worker’s wallet). **Workers** can **top up** the wallet and pay for **featured** placement (homepage section). **Admins** see aggregate stats.

**Stack:** **Next.js 15** (App Router) under **`frontend/`** + **FastAPI** under **`backend/`** + **PostgreSQL 18** (Alembic). **Pakistan first** (`country` default `PK`, cities in UI); schema supports **worldwide** expansion via `country` + `city` fields.

## Quick start (Docker — full stack, one `.env`)

```bash
cp .env.example .env
docker compose up --build
docker compose exec api python scripts/seed_demo.py
```

`docker-compose.yml` loads the **same root `.env`** into **`api`**, **`web`**, and substitutes variables for **`db`**. Open [http://localhost:3000](http://localhost:3000). Demo logins: phones `03000000000`–`03000000002`, password `Demo1234!`.

- **Sign up:** phone number is **OTP-verified** before an account is created (`POST /auth/otp/request` → enter the code → `POST /auth/register`). Local/demo uses the `console` SMS provider (code is logged, not sent — `docker compose logs api`); set `SMS_PROVIDER=twilio` + `TWILIO_*` to actually deliver SMS. Repeated failed logins **lock the account** for `LOGIN_LOCKOUT_MINUTES`.
- **Customer:** `/customer/jobs`, post jobs, accept bids, confirm completion. A posted job is **broadcast for 10 minutes** (`DISPATCH_WINDOW_MINUTES`) to available workers whose **skill + city** match; the job page shows a **live countdown** and how many workers it reached, then **auto-expires** with a one-click **re-post**. **Nearby workers** uses GPS or a **city list**; workers share location from **`/worker/dashboard`**.
- **Job completion is dual-confirm:** the assigned worker marks work done (`pending_completion`), the customer confirms to finalize (`completed`) — neither side can unilaterally close a job. Cancelling a job **after** a bid was accepted **refunds the platform fee** to the worker's wallet (with a matching ledger entry).
- **Live map (accepted job):** OSM map, worker pin, optional job site, OSRM route. API: `GET/POST /jobs/{id}/tracking`, `PATCH /jobs/{id}/site`.
- **Worker:** sign up → **KYC** at `/worker/profile` (CNIC photo **+ police character certificate** uploaded to object storage, skills, city). Verification badge is `pending` until an admin approves; workers can bid while pending (a **rejected** KYC blocks bidding). `/worker/dashboard` shows a **skill/city-matched live feed** with the 10-min countdown and an online/offline toggle. `/worker/wallet` shows the balance and a **top-up request** form (JazzCash / Easypaisa / bank transfer + reference) — the wallet is credited only once an admin verifies and approves it; a **negative balance blocks new bids** until topped up.
- **Admin:** `/admin` (after seeding admin user) — dashboard stats, **wallet top-up review queue** (approve/reject), **wallet integrity check** (`GET /admin/wallet/reconcile` — flags any wallet whose balance doesn't equal the sum of its own ledger; should always be empty), and the **KYC review queue** (view documents, verify / reject with reason).

MinIO (local S3) console: [http://localhost:9001](http://localhost:9001) (`goinworks` / `goinworks-secret`).

### What still needs your own credentials

These are wired with a working seam but intentionally **not** faked with fabricated credentials:

- **Real SMS delivery** — set `SMS_PROVIDER=twilio` + `TWILIO_ACCOUNT_SID`/`TWILIO_AUTH_TOKEN`/`TWILIO_FROM_NUMBER` (or add another provider branch in `backend/app/sms.py`).
- **Automated payment gateway** (JazzCash/Easypaisa/Safepay) — today, top-ups are a manual request + admin-approval flow (`POST /wallet/topup/request`, `POST /admin/topups/{id}/approve`). A real integration replaces the human "Approve" click with a webhook calling the same credit path in `backend/app/routers/admin.py`.
- **Error tracking** — set `SENTRY_DSN` (backend + server/edge) and `NEXT_PUBLIC_SENTRY_DSN` (browser) to activate; both are no-ops until set. Optional `SENTRY_ORG`/`SENTRY_PROJECT`/`SENTRY_AUTH_TOKEN` enable build-time source map upload.

### Backend tests

```bash
docker compose exec api pip install -r requirements-dev.txt
docker compose exec api pytest
```

Runs against a disposable `<POSTGRES_DB>_test` database (created, migrated, and dropped automatically) — covers fee charge/refund, wallet reconciliation, dispatch matching/expiry, KYC gating, dual-confirm completion, login lockout, and OTP-gated registration.

### Environment (single `.env`)

| Area | Variables |
|------|-----------|
| **Postgres** | `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST`, `POSTGRES_PORT` (used by the `db` container and to **build** `DATABASE_URL` for the API when `DATABASE_URL` is left empty). |
| **API** | Optional full **`DATABASE_URL`** (`postgresql+psycopg2://…`, e.g. Neon). Otherwise **`JWT_SECRET`**, **`CORS_ORIGINS`**, fees, etc. **`DISPATCH_WINDOW_MINUTES`** (default `10`) — how long a posted job is broadcast to matched workers before it auto-expires. |
| **Object storage** | KYC documents (CNIC photo + police character certificate) go to S3-compatible storage: **`S3_ENDPOINT_URL`** (empty for AWS S3; `http://minio:9000` for the bundled MinIO), **`S3_REGION`**, **`S3_BUCKET`**, **`S3_ACCESS_KEY_ID`**, **`S3_SECRET_ACCESS_KEY`**, **`S3_FORCE_PATH_STYLE`** (`true` for MinIO, `false` for AWS). Files are stored **privately** and streamed back through the authenticated API. |
| **Next.js** | **`API_BASE_URL`** — FastAPI base URL for server-side proxy (Compose: `http://api:8000`). **`NEXT_PUBLIC_APP_URL`** — browser URL of the app (`http://localhost:3000`). Legacy: **`API_INTERNAL_URL`** is still read if `API_BASE_URL` is unset. |

Copy **`.env.example`** → **`.env`** at the **repository root**. `frontend/next.config.ts` loads **`../.env`** when you run Next from `frontend/`, so **`npm run dev`** does not require a second file. If you still have **`.env.backend`** / **`.env.frontend`** from an older layout, merge their keys into one root **`.env`** (Compose only reads **`.env`** now).

**Local Next without Docker:**

```bash
cd frontend && npm install && npm run dev
```

Use **`API_BASE_URL=http://127.0.0.1:8000`** in root **`.env`** when FastAPI runs on the host.

After pulling changes, run **`cd frontend && npm ci`** (or `npm install`) so `node_modules` matches **`package-lock.json`**.

### PostgreSQL 18 Docker volume

Official **`postgres:18`** images expect the volume at **`/var/lib/postgresql`**. If the DB container exits after an older layout:

```bash
docker compose down -v
docker compose up --build
```

### Layout

| Path | Role |
|------|------|
| **`.env`** / **`.env.example`** | **Full stack** — Docker Compose + defaults for deploy docs. |
| **`frontend/`** | Next.js app (`package.json`, `src/`, `Dockerfile`, `Dockerfile.dev`). **Deploy root** for Vercel / static Docker build (`context: ./frontend`). |
| **`backend/`** | FastAPI + Alembic. **Deploy root** for Render / API image (`context: ./backend`). |
| `frontend/src/app/customer/*` | Customer UX |
| `frontend/src/app/worker/*` | Worker UX |
| `frontend/src/app/admin/*` | Admin UX |
| `backend/app/routers/*` | REST API |
| `backend/alembic/versions/*` | DB migrations |

Next.js calls FastAPI via **server** `fetch` using the **`giw_token`** httpOnly cookie (`/api/auth/*` sets it; `/api/platform/[[...path]]` proxies authenticated API calls).

### Deploy notes

Production topology: **backend on Vercel** (serverless), **frontend on Netlify**, **Postgres on Neon**.

- **Backend (Vercel):** **Root Directory** **`backend`** (serverless Python via `backend/api/index.py` + `backend/vercel.json`). Env: copy from **`backend/.env.example`** — **`DATABASE_URL`** (single var, Neon's *pooled* connection string), **`JWT_SECRET`**, **`CORS_ORIGINS`** (your Netlify origin). Migrations don't run automatically on Vercel — run `alembic upgrade head` manually against Neon's *direct* connection before deploying schema changes. Details: `deploy/vercel.md`.
- **Frontend (Netlify):** **Base directory** **`frontend`** (`frontend/netlify.toml` + `@netlify/plugin-nextjs`). Env: **`API_BASE_URL`** (your Vercel backend URL — required, no default), **`NEXT_PUBLIC_APP_URL`**. Details: `deploy/netlify.md`.
- **Postgres (Neon):** create a project, use the **pooled** connection string for `DATABASE_URL` at runtime and the **direct** one for running migrations. `sslmode=require` is included in Neon's connection string by default.
- **Alternative hosts:** `deploy/render.md` (always-on API, no cold starts), `deploy/k8s/README.md`, `deploy/ecs/README.md`, `deploy/azure-app-service.md`.
