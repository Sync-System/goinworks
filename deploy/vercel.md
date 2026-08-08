# Deploy the backend (FastAPI) to Vercel

The frontend deploys separately to **Netlify** (`deploy/netlify.md`) — this doc is
only for the FastAPI API, using a Postgres database on **Neon**.

## 1. Create the project

- **New Project** → import this repo.
- **Root Directory:** `backend`
- **Framework Preset:** Other
- Vercel auto-detects `backend/api/index.py` as a Python serverless function (via
  `backend/vercel.json`, which rewrites every path to it) and installs
  `backend/requirements.txt` automatically.

## 2. Set environment variables

Copy every key from `backend/.env.example` into **Project → Settings →
Environment Variables**. The two that need real values before first deploy:

- **`DATABASE_URL`** — from Neon (see below). This is the *only* database
  variable the app needs; `POSTGRES_*` pieces are just a local-Docker fallback
  and are ignored whenever `DATABASE_URL` is set.
- **`JWT_SECRET`** — `openssl rand -hex 32`. `ENVIRONMENT=production` (already
  the default in `.env.example`) makes the app refuse to boot with the
  placeholder secret, so this one is required.
- **`CORS_ORIGINS`** — your Netlify site's exact origin (e.g.
  `https://your-site.netlify.app`).

## 3. Get the Neon connection strings (you need both)

Neon dashboard → your project → **Connection Details** → toggle **"Pooled
connection"** to see both variants:

| Use | Connection | Why |
|---|---|---|
| **Runtime** (`DATABASE_URL` in Vercel) | **Pooled** (hostname has `-pooler`) | Vercel functions are short-lived and run many in parallel — without PgBouncer in front, they exhaust Neon's connection limit fast. The app also switches SQLAlchemy to `NullPool` when it detects `VERCEL=1` (see `backend/app/db/session.py`), which only helps if the URL is already the pooled one. |
| **Migrations** (run from your machine / CI) | **Direct** (no `-pooler`) | Schema changes (`alembic upgrade head`) run once, not per-request — run them against the direct connection to avoid any pooler edge cases with DDL. |

Both are `postgresql://...` — SQLAlchemy needs the `+psycopg2` driver marker:

```
postgresql+psycopg2://USER:PASSWORD@HOST/DBNAME?sslmode=require
```

## 4. Run migrations (Vercel does not run these for you)

Unlike the Docker image (`docker-entrypoint.sh` runs `alembic upgrade head` on
every container start), a Vercel serverless function has no startup hook —
migrations must be run **manually**, once per schema change, from your machine
or a CI step:

```bash
cd backend
DATABASE_URL="<Neon DIRECT connection string>" alembic upgrade head
```

Do this **before** deploying code that depends on the new schema, and again any
time you add a migration.

## 5. Deploy

Push to the branch Vercel is tracking, or `vercel --prod` from `backend/`.
Verify with:

```bash
curl https://<your-project>.vercel.app/health
curl https://<your-project>.vercel.app/health/db
```

Then set `API_BASE_URL=https://<your-project>.vercel.app` in the **frontend's**
Netlify environment variables (see `deploy/netlify.md`).

## Known limitations of this setup

- **Cold starts.** The first request after idle time pays a Python interpreter +
  dependency import cost. Fine for an MVP; if it matters later, look at Vercel's
  Fluid Compute or move the API to an always-on host (Render/Fly/ECS —
  `deploy/render.md` / `deploy/ecs/README.md` still work unchanged).
- **Request duration limits.** Default execution limits are short (10s Hobby /
  60s Pro, longer with Fluid Compute). Not an issue for normal API calls; watch
  it if KYC document uploads to S3/MinIO are slow on a poor connection.
- **Request body size limits.** Vercel caps request body size per plan (a few
  MB). `UPLOAD_MAX_BYTES` defaults to 8 MB in the app — if uploads fail with a
  413 before reaching the app, lower `UPLOAD_MAX_BYTES` or check your plan's
  limit.
- **No background jobs.** The dispatch-window expiry is a lazy sweep on read
  (see `backend/app/routers/jobs.py`), not a cron — this already works fine on
  serverless since it doesn't depend on a long-running process.
