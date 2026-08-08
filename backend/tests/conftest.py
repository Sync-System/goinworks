"""Test fixtures.

Runs against a real, disposable Postgres database (not SQLite) — several columns
use Postgres-only types (UUID, Numeric, timezone-aware timestamps) so this is the
only way to get faithful coverage of the actual money and matching logic.

IMPORTANT: the DATABASE_URL env override below must happen before any `app.*`
module is imported, since `app.core.config.get_settings()` is `@lru_cache`d and
`app.main` reads it at import time. conftest.py's module-level code runs during
pytest collection, before test files import `app.main` — do not move this into a
fixture, it would run too late.
"""

import os

_host = os.environ.get("POSTGRES_HOST", "127.0.0.1")
_port = os.environ.get("POSTGRES_PORT", "5432")
_user = os.environ.get("POSTGRES_USER", "goinworks")
_password = os.environ.get("POSTGRES_PASSWORD", "goinworks")
_test_db_name = os.environ.get("POSTGRES_DB", "goinworks") + "_test"

os.environ["DATABASE_URL"] = f"postgresql+psycopg2://{_user}:{_password}@{_host}:{_port}/{_test_db_name}"
os.environ["ALLOW_WALLET_DEMO_TOPUP"] = "true"
os.environ["ENVIRONMENT"] = "test"

import subprocess  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _admin_db_url() -> str:
    return f"postgresql+psycopg2://{_user}:{_password}@{_host}:{_port}/postgres"


@pytest.fixture(scope="session", autouse=True)
def _test_database():
    admin_engine = create_engine(_admin_db_url(), isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{_test_db_name}"'))
        conn.execute(text(f'CREATE DATABASE "{_test_db_name}"'))
    admin_engine.dispose()

    subprocess.run(
        ["alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        check=True,
        env=os.environ.copy(),
    )
    yield

    from app.db.session import get_engine

    get_engine().dispose()  # close pooled connections before dropping the DB

    admin_engine = create_engine(_admin_db_url(), isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :db AND pid <> pg_backend_pid()"
            ),
            {"db": _test_db_name},
        )
        conn.execute(text(f'DROP DATABASE IF EXISTS "{_test_db_name}"'))
    admin_engine.dispose()


_TABLES = (
    "wallet_topup_requests, phone_otps, reviews, job_live_locations, bids, jobs, "
    "wallet_ledger, worker_wallets, worker_skills, users"
)


@pytest.fixture(autouse=True)
def _clean_tables():
    from app.db.session import get_engine

    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {_TABLES} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def db_session():
    from app.db.session import get_session_factory

    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


def auth_headers(user_id, role: str) -> dict:
    from app.core.security import create_access_token

    token = create_access_token(str(user_id), {"role": role})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def make_user(db_session):
    """Factory: create a fully-formed user directly via the ORM (bypasses OTP)."""

    from app.core.security import hash_password
    from app.models import User, WorkerSkill, WorkerWallet

    created = []

    def _make(
        *,
        role: str,
        phone: str,
        full_name: str = "Test User",
        city: str | None = "karachi",
        skills: list[str] | None = None,
        kyc_status: str = "verified",
        wallet_balance: int = 0,
    ) -> User:
        u = User(
            phone=phone,
            password_hash=hash_password("Demo1234!"),
            full_name=full_name,
            role=role,
            country="PK",
            city=city,
            profile_completed=True,
            is_worker_available=True,
        )
        if role == "worker":
            u.cnic_number = "4220123456789"
            u.cnic_photo_url = "kyc/demo/cnic.jpg"
            u.police_certificate_url = "kyc/demo/police.jpg"
            u.kyc_status = kyc_status
        db_session.add(u)
        db_session.flush()
        if role == "worker":
            db_session.add(WorkerWallet(user_id=u.id, balance_minor=wallet_balance))
            for s in skills or []:
                db_session.add(WorkerSkill(user_id=u.id, skill=s))
        db_session.commit()
        db_session.refresh(u)
        created.append(u)
        return u

    return _make
