"""Create demo users in Postgres (run inside API container, or anywhere with
network access to the DB).

  docker compose exec api python scripts/seed_demo.py

Uses the same env as the API (`DATABASE_URL` or `POSTGRES_*` — see root `.env.example`).
Refuses to run when ENVIRONMENT=production unless ALLOW_DEMO_SEED=1.

The actual seeding logic lives in `app/seed_demo.py` and is shared with
`POST /admin/seed-demo` (same guard) for hosts with no shell access (Vercel).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_root = Path(__file__).resolve().parents[1]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

if os.environ.get("ENVIRONMENT", "development").lower() in ("production", "prod"):
    if os.environ.get("ALLOW_DEMO_SEED", "").strip().lower() not in ("1", "true", "yes"):
        print(
            "Refusing seed_demo: ENVIRONMENT is production. Set ALLOW_DEMO_SEED=1 to override.",
            file=sys.stderr,
        )
        sys.exit(1)

from app.db.session import get_session_factory
from app.seed_demo import seed_demo_users


def main() -> None:
    Session = get_session_factory()
    db = Session()
    try:
        lines = seed_demo_users(db)
        print("Seeded demo users:")
        for line in lines:
            print(" ", line)
    finally:
        db.close()


if __name__ == "__main__":
    main()
