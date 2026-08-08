import os
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

_engine = None
_SessionLocal = None


def get_engine():
    global _engine
    if _engine is None:
        # On Vercel each invocation is a short-lived, isolated process — a warm
        # in-process pool just holds idle connections against Neon between calls.
        # NullPool opens one connection per request instead; use Neon's *pooled*
        # (PgBouncer) connection string as DATABASE_URL so that's still cheap.
        kwargs: dict = {"pool_pre_ping": True}
        if os.environ.get("VERCEL"):
            kwargs = {"poolclass": NullPool}
        _engine = create_engine(get_settings().DATABASE_URL, **kwargs)
    return _engine


def get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=get_engine())
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
