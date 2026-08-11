import os
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.deps import get_current_user
from app.models import Bid, Job, User, WalletLedger, WalletTopupRequest, WorkerSkill, WorkerWallet
from app.schemas import KycRejectIn, TopupRejectIn
from app.seed_demo import seed_demo_users

router = APIRouter(prefix="/admin", tags=["admin"])


def _require_admin(user: User) -> None:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin only")


def _kyc_row(db: Session, u: User) -> dict:
    skills = db.execute(select(WorkerSkill.skill).where(WorkerSkill.user_id == u.id)).scalars().all()
    return {
        "id": str(u.id),
        "full_name": u.full_name,
        "phone": u.phone,
        "city": u.city,
        "country": u.country,
        "skills": list(skills),
        "kyc_status": u.kyc_status,
        "cnic_number": u.cnic_number,
        "cnic_photo_url": u.cnic_photo_url,
        "police_certificate_url": u.police_certificate_url,
        "kyc_submitted_at": u.kyc_submitted_at.isoformat() if u.kyc_submitted_at else None,
        "kyc_reviewed_at": u.kyc_reviewed_at.isoformat() if u.kyc_reviewed_at else None,
        "kyc_rejection_reason": u.kyc_rejection_reason,
    }


@router.post("/seed-demo")
def admin_seed_demo(db: Session = Depends(get_db)):
    """Create/refresh the 3 demo accounts (admin/customer/worker) over HTTP.

    No auth required — there's no admin account to authenticate as on a freshly
    migrated, empty database, which is exactly when this is needed (e.g. Vercel,
    where there's no shell to run `scripts/seed_demo.py`). Guarded the same way
    the CLI script is: refuses on ENVIRONMENT=production unless ALLOW_DEMO_SEED=1
    is also set, so this can't be hit by accident (or by a stranger) once real
    users exist.
    """
    s = get_settings()
    if (s.ENVIRONMENT or "development").lower() in ("production", "prod"):
        if os.environ.get("ALLOW_DEMO_SEED", "").strip().lower() not in ("1", "true", "yes"):
            raise HTTPException(
                status_code=403,
                detail="Set ALLOW_DEMO_SEED=1 to seed demo users in production.",
            )
    lines = seed_demo_users(db)
    return {"ok": True, "seeded": lines}


@router.get("/stats")
def admin_stats(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require_admin(user)
    n_users = db.scalar(select(func.count()).select_from(User)) or 0
    n_jobs = db.scalar(select(func.count()).select_from(Job)) or 0
    n_bids = db.scalar(select(func.count()).select_from(Bid)) or 0
    return {"users": n_users, "jobs": n_jobs, "bids": n_bids}


@router.get("/users")
def admin_users(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    limit: int = 50,
):
    _require_admin(user)
    rows = db.execute(select(User).order_by(User.created_at.desc()).limit(min(limit, 200))).scalars().all()
    return [
        {
            "id": str(u.id),
            "phone": u.phone,
            "full_name": u.full_name,
            "role": u.role,
            "country": u.country,
            "city": u.city,
            "profile_completed": u.profile_completed,
            "kyc_status": u.kyc_status,
            "created_at": u.created_at.isoformat(),
        }
        for u in rows
    ]


@router.get("/kyc")
def admin_kyc_queue(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    status: str = "pending",
    limit: int = 100,
):
    """Workers awaiting (or already through) KYC review. Filter by kyc_status."""
    _require_admin(user)
    q = select(User).where(User.role == "worker")
    if status:
        q = q.where(User.kyc_status == status)
    rows = db.execute(q.order_by(User.kyc_submitted_at.desc().nullslast()).limit(min(limit, 200))).scalars().all()
    return [_kyc_row(db, u) for u in rows]


@router.post("/kyc/{user_id}/verify")
def admin_kyc_verify(
    user_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require_admin(user)
    worker = db.get(User, user_id)
    if not worker or worker.role != "worker":
        raise HTTPException(status_code=404, detail="Worker not found")
    worker.kyc_status = "verified"
    worker.kyc_reviewed_at = datetime.now(UTC)
    worker.kyc_reviewed_by = user.id
    worker.kyc_rejection_reason = None
    db.add(worker)
    db.commit()
    return {"ok": True, "kyc_status": worker.kyc_status}


@router.post("/kyc/{user_id}/reject")
def admin_kyc_reject(
    user_id: UUID,
    body: KycRejectIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require_admin(user)
    worker = db.get(User, user_id)
    if not worker or worker.role != "worker":
        raise HTTPException(status_code=404, detail="Worker not found")
    worker.kyc_status = "rejected"
    worker.kyc_reviewed_at = datetime.now(UTC)
    worker.kyc_reviewed_by = user.id
    worker.kyc_rejection_reason = body.reason.strip()
    db.add(worker)
    db.commit()
    return {"ok": True, "kyc_status": worker.kyc_status}


@router.get("/wallet/reconcile")
def admin_wallet_reconcile(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Integrity check: each wallet's balance must equal the sum of its own ledger.

    Any mismatch here means a code path moved a balance without writing a ledger
    entry (or vice versa) — treat a non-empty result as a P0 bug, not noise.
    """
    _require_admin(user)
    ledger_sums = dict(
        db.execute(
            select(WalletLedger.user_id, func.coalesce(func.sum(WalletLedger.amount_minor), 0)).group_by(
                WalletLedger.user_id
            )
        ).all()
    )
    wallets = db.execute(select(WorkerWallet)).scalars().all()
    mismatches = []
    for w in wallets:
        expected = int(ledger_sums.get(w.user_id, 0))
        if expected != w.balance_minor:
            owner = db.get(User, w.user_id)
            mismatches.append(
                {
                    "user_id": str(w.user_id),
                    "full_name": owner.full_name if owner else None,
                    "wallet_balance_minor": w.balance_minor,
                    "ledger_sum_minor": expected,
                    "diff_minor": w.balance_minor - expected,
                }
            )
    return {"checked": len(wallets), "mismatches": mismatches}


def _topup_row(db: Session, r: WalletTopupRequest) -> dict:
    owner = db.get(User, r.user_id)
    return {
        "id": str(r.id),
        "user_id": str(r.user_id),
        "full_name": owner.full_name if owner else None,
        "phone": owner.phone if owner else None,
        "amount_minor": r.amount_minor,
        "method": r.method,
        "provider_reference": r.provider_reference,
        "status": r.status,
        "admin_note": r.admin_note,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
    }


@router.get("/topups")
def admin_topup_queue(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    status: str = "pending",
    limit: int = 100,
):
    _require_admin(user)
    q = select(WalletTopupRequest)
    if status:
        q = q.where(WalletTopupRequest.status == status)
    rows = db.execute(q.order_by(WalletTopupRequest.created_at.desc()).limit(min(limit, 200))).scalars().all()
    return [_topup_row(db, r) for r in rows]


@router.post("/topups/{topup_id}/approve")
def admin_topup_approve(
    topup_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Credit the worker's wallet for a manually-verified top-up (JazzCash/Easypaisa/bank).

    This is the seam a real payment gateway webhook replaces later — an automated
    integration would call this same credit path instead of a human clicking Approve.
    """
    _require_admin(user)
    req = db.get(WalletTopupRequest, topup_id)
    if not req:
        raise HTTPException(status_code=404, detail="Top-up request not found")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail="Already reviewed")
    w = db.get(WorkerWallet, req.user_id)
    if not w:
        w = WorkerWallet(user_id=req.user_id, balance_minor=0)
        db.add(w)
        db.flush()
    w.balance_minor += req.amount_minor
    db.add(w)
    db.add(
        WalletLedger(
            user_id=req.user_id,
            amount_minor=req.amount_minor,
            entry_type="topup",
            note=f"Top-up approved ({req.method}, ref={req.provider_reference or 'n/a'})",
        )
    )
    req.status = "approved"
    req.reviewed_by = user.id
    req.reviewed_at = datetime.now(UTC)
    db.add(req)
    db.commit()
    return {"ok": True, "balance_minor": w.balance_minor}


@router.post("/topups/{topup_id}/reject")
def admin_topup_reject(
    topup_id: UUID,
    body: TopupRejectIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require_admin(user)
    req = db.get(WalletTopupRequest, topup_id)
    if not req:
        raise HTTPException(status_code=404, detail="Top-up request not found")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail="Already reviewed")
    req.status = "rejected"
    req.admin_note = body.reason.strip()
    req.reviewed_by = user.id
    req.reviewed_at = datetime.now(UTC)
    db.add(req)
    db.commit()
    return {"ok": True}


@router.get("/workers/featured")
def admin_featured_preview(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require_admin(user)
    now = datetime.now(UTC)
    rows = db.execute(
        select(User)
        .where(User.role == "worker", User.featured_until.is_not(None), User.featured_until > now)
        .order_by(User.featured_until.desc())
        .limit(50)
    ).scalars().all()
    return [{"id": str(u.id), "full_name": u.full_name, "featured_until": u.featured_until.isoformat() if u.featured_until else None} for u in rows]
