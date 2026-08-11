"""Shared demo-user seeding logic, used by both `scripts/seed_demo.py` (CLI) and
`POST /admin/seed-demo` (HTTP — for hosts like Vercel with no shell access).
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import User, WalletLedger, WorkerSkill, WorkerWallet

DEMO_PASSWORD = "Demo1234!"


def _sync_worker_skills(db: Session, user_id, skills: list[str]) -> None:
    db.execute(delete(WorkerSkill).where(WorkerSkill.user_id == user_id))
    for s in skills:
        db.add(WorkerSkill(user_id=user_id, skill=s))


def _upsert_user(
    db: Session,
    *,
    phone: str,
    full_name: str,
    role: str,
    with_wallet: bool = False,
    skills: list[str] | None = None,
) -> None:
    row = db.execute(select(User).where(User.phone == phone)).scalar_one_or_none()
    if row:
        row.password_hash = hash_password(DEMO_PASSWORD)
        row.full_name = full_name
        row.role = role
        row.country = "PK"
        row.city = "karachi"
        row.profile_completed = True
        if role == "worker":
            row.cnic_number = row.cnic_number or "4220123456789"
            row.cnic_photo_url = row.cnic_photo_url or "https://example.com/cnic-demo.jpg"
            row.police_certificate_url = row.police_certificate_url or "https://example.com/police-cert-demo.pdf"
            row.kyc_status = "verified"
            row.kyc_submitted_at = row.kyc_submitted_at or datetime.now(UTC)
            row.kyc_reviewed_at = datetime.now(UTC)
        else:
            row.cnic_number = None
            row.cnic_photo_url = None
        u = row
    else:
        u = User(
            phone=phone,
            password_hash=hash_password(DEMO_PASSWORD),
            full_name=full_name,
            role=role,
            country="PK",
            city="karachi",
            profile_completed=True,
            cnic_number="4220123456789" if role == "worker" else None,
            cnic_photo_url="https://example.com/cnic-demo.jpg" if role == "worker" else None,
            police_certificate_url="https://example.com/police-cert-demo.pdf" if role == "worker" else None,
            kyc_status="verified" if role == "worker" else "unverified",
            kyc_submitted_at=datetime.now(UTC) if role == "worker" else None,
            kyc_reviewed_at=datetime.now(UTC) if role == "worker" else None,
        )
        db.add(u)
    db.flush()
    if role == "worker" and skills:
        _sync_worker_skills(db, u.id, skills)
    if with_wallet or role == "worker":
        if not db.get(WorkerWallet, u.id):
            db.add(WorkerWallet(user_id=u.id, balance_minor=50_000))
            db.add(
                WalletLedger(
                    user_id=u.id,
                    amount_minor=50_000,
                    entry_type="topup",
                    note="Demo seed initial balance",
                )
            )
    if role == "worker":
        u.last_lat = Decimal("24.8607")
        u.last_lng = Decimal("67.0011")
        u.location_updated_at = datetime.now(UTC)
    db.add(u)


def seed_demo_users(db: Session) -> list[str]:
    """Create/refresh the three demo accounts. Returns a list of "role phone" lines."""
    _upsert_user(db, phone="03000000001", full_name="Demo Customer", role="customer")
    _upsert_user(
        db,
        phone="03000000002",
        full_name="Demo Worker",
        role="worker",
        with_wallet=True,
        skills=["electrician", "plumber"],
    )
    _upsert_user(db, phone="03000000000", full_name="Demo Admin", role="admin")
    db.commit()
    return [
        f"admin    03000000000 / {DEMO_PASSWORD}",
        f"customer 03000000001 / {DEMO_PASSWORD}",
        f"worker   03000000002 / {DEMO_PASSWORD}",
    ]
