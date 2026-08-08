from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.deps import get_current_user
from app.models import Bid, Job, JobLiveLocation, User, WalletLedger, WorkerSkill, WorkerWallet
from app.profile_completion import refresh_profile_completed, worker_profile_block_detail
from app.schemas import BidCreateIn, JobCreateIn, JobSiteIn, JobTrackingIn

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _require_customer(user: User) -> None:
    if user.role != "customer":
        raise HTTPException(status_code=403, detail="Only customers can do this")


def _require_worker(user: User) -> None:
    if user.role != "worker":
        raise HTTPException(status_code=403, detail="Only workers can do this")


def _dispatch_window() -> timedelta:
    return timedelta(minutes=get_settings().DISPATCH_WINDOW_MINUTES)


def _expire_stale_jobs(db: Session) -> None:
    """Lazy sweep: open jobs past their broadcast window become `expired`.

    Called at the top of read endpoints so expiry happens without a background worker.
    """
    now = datetime.now(UTC)
    result = db.execute(
        update(Job)
        .where(Job.status == "open", Job.expires_at.is_not(None), Job.expires_at < now)
        .values(status="expired")
    )
    if result.rowcount:
        db.commit()


def _worker_skill_set(db: Session, user_id: UUID) -> set[str]:
    rows = db.execute(select(WorkerSkill.skill).where(WorkerSkill.user_id == user_id)).scalars().all()
    return set(rows)


def _matched_worker_count(db: Session, job: Job) -> int:
    """Available, profile-complete workers in the job's city whose skills cover it."""
    return int(
        db.scalar(
            select(func.count(func.distinct(User.id)))
            .select_from(User)
            .join(WorkerSkill, WorkerSkill.user_id == User.id)
            .where(
                User.role == "worker",
                User.is_worker_available.is_(True),
                User.profile_completed.is_(True),
                User.kyc_status != "rejected",
                User.city == job.city,
                WorkerSkill.skill == job.category,
            )
        )
        or 0
    )


def _assigned_worker_id(db: Session, job: Job) -> UUID | None:
    if not job.accepted_bid_id:
        return None
    bid = db.get(Bid, job.accepted_bid_id)
    return bid.worker_id if bid else None


def _clear_job_tracking(db: Session, job_id: UUID) -> None:
    db.execute(delete(JobLiveLocation).where(JobLiveLocation.job_id == job_id))


def _rating_avg(u: User) -> float:
    if u.rating_count and int(u.rating_count) > 0:
        return round(float(u.rating_sum) / int(u.rating_count), 2)
    return 0.0


def _assigned_worker_profile(db: Session, job: Job) -> dict | None:
    wid = _assigned_worker_id(db, job)
    if wid is None:
        return None
    worker = db.get(User, wid)
    if not worker:
        return None
    return {
        "id": str(worker.id),
        "full_name": worker.full_name,
        "rating_avg": _rating_avg(worker),
        "rating_count": int(worker.rating_count or 0),
        "avatar_url": worker.avatar_url,
    }


def _recommended_price(db: Session, job: Job) -> int:
    """Market-ish recommendation: same city/category accepted prices, fallback to budget midpoint."""
    avg = db.scalar(
        select(func.avg(Job.accepted_price_minor)).where(
            Job.category == job.category,
            Job.city == job.city,
            Job.accepted_price_minor.is_not(None),
        )
    )
    if avg is not None:
        market = int(round(float(avg)))
    else:
        market = int(round((job.budget_min + job.budget_max) / 2))
    return max(job.budget_min, min(job.budget_max, market))


def _job_card(db: Session, job: Job, bid: Bid | None = None) -> dict:
    aw = _assigned_worker_id(db, job)
    return {
        "id": str(job.id),
        "customer_id": str(job.customer_id),
        "assigned_worker_id": str(aw) if aw else None,
        "assigned_worker": _assigned_worker_profile(db, job),
        "title": job.title,
        "description": job.description,
        "category": job.category,
        "country": job.country,
        "city": job.city,
        "area": job.area,
        "budget_min": job.budget_min,
        "budget_max": job.budget_max,
        "recommended_price": _recommended_price(db, job),
        "status": job.status,
        "accepted_bid_id": str(job.accepted_bid_id) if job.accepted_bid_id else None,
        "accepted_price_minor": job.accepted_price_minor,
        "platform_fee_minor": job.platform_fee_minor,
        "created_at": job.created_at.isoformat(),
        "expires_at": job.expires_at.isoformat() if job.expires_at else None,
        "request_expires_at": job.expires_at.isoformat() if job.expires_at else None,
        "bid": None
        if bid is None
        else {
            "id": str(bid.id),
            "amount": bid.amount,
            "message": bid.message,
            "eta": bid.eta,
            "status": bid.status,
            "created_at": bid.created_at.isoformat(),
        },
    }


@router.get("")
def list_jobs(
    db: Session = Depends(get_db),
    country: str | None = None,
    city: str | None = None,
    status: str | None = "open",
):
    _expire_stale_jobs(db)
    q = select(Job).order_by(Job.created_at.desc())
    if country:
        q = q.where(Job.country == country.upper())
    if city:
        q = q.where(Job.city == city.lower())
    if status:
        q = q.where(Job.status == status)
    rows = db.execute(q).scalars().all()
    return [_job_card(db, j) for j in rows]


@router.get("/feed")
def worker_feed(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Live requests for the signed-in worker.

    Returns only open, non-expired jobs in the worker's city whose category matches
    one of their skills and that they have not bid on yet. Empty while the worker is
    marked unavailable (offline).
    """
    _require_worker(user)
    _expire_stale_jobs(db)
    window_minutes = get_settings().DISPATCH_WINDOW_MINUTES
    if not user.is_worker_available:
        return {"available": False, "window_minutes": window_minutes, "jobs": []}
    skills = _worker_skill_set(db, user.id)
    if not skills or not (user.city or "").strip():
        return {"available": True, "window_minutes": window_minutes, "jobs": []}
    now = datetime.now(UTC)
    already_bid = select(Bid.job_id).where(Bid.worker_id == user.id)
    rows = db.execute(
        select(Job)
        .where(
            Job.status == "open",
            Job.expires_at.is_not(None),
            Job.expires_at > now,
            Job.city == user.city,
            Job.category.in_(skills),
            Job.id.not_in(already_bid),
        )
        .order_by(Job.created_at.desc())
        .limit(30)
    ).scalars().all()
    return {"available": True, "window_minutes": window_minutes, "jobs": [_job_card(db, j) for j in rows]}


@router.get("/me")
def my_jobs(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _expire_stale_jobs(db)
    if user.role == "customer":
        rows = db.execute(
            select(Job).where(Job.customer_id == user.id).order_by(Job.created_at.desc())
        ).scalars().all()
        return {"role": "customer", "jobs": [_job_card(db, j) for j in rows]}
    if user.role == "worker":
        rows = db.execute(
            select(Job, Bid)
            .join(Bid, Bid.job_id == Job.id)
            .where(Bid.worker_id == user.id)
            .order_by(Bid.created_at.desc())
        ).all()
        return {"role": "worker", "jobs": [_job_card(db, j, b) for j, b in rows]}
    rows = db.execute(select(Job).order_by(Job.created_at.desc()).limit(100)).scalars().all()
    return {"role": "admin", "jobs": [_job_card(db, j) for j in rows]}


@router.post("")
def create_job(
    body: JobCreateIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require_customer(user)
    refresh_profile_completed(db, user)
    if not user.profile_completed:
        raise HTTPException(status_code=400, detail="Complete your profile first (add country and city)")
    if body.budget_max < body.budget_min:
        raise HTTPException(status_code=400, detail="Invalid budget range")
    s = get_settings()
    site_lat = Decimal(str(body.site_lat)) if body.site_lat is not None else None
    site_lng = Decimal(str(body.site_lng)) if body.site_lng is not None else None
    if (site_lat is None) ^ (site_lng is None):
        raise HTTPException(status_code=400, detail="Provide both site_lat and site_lng, or neither")
    job = Job(
        customer_id=user.id,
        title=body.title.strip(),
        description=body.description.strip(),
        category=body.category.strip().lower(),
        country=(body.country or "PK").upper(),
        city=body.city.strip().lower(),
        area=body.area.strip(),
        budget_min=body.budget_min,
        budget_max=body.budget_max,
        scheduled_at=body.scheduled_at,
        platform_fee_rate=Decimal(str(s.PLATFORM_FEE_RATE)),
        expires_at=datetime.now(UTC) + _dispatch_window(),
        site_lat=site_lat,
        site_lng=site_lng,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return {
        "id": str(job.id),
        "expires_at": job.expires_at.isoformat() if job.expires_at else None,
        "matched_workers": _matched_worker_count(db, job),
    }


@router.get("/{job_id}/tracking")
def get_job_tracking(
    job_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Customer + assigned worker only. Active while the job is in progress (including
    while awaiting the customer's completion confirmation)."""
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status not in ("in_progress", "pending_completion"):
        raise HTTPException(status_code=400, detail="Live map is only available while the job is in progress")
    wid = _assigned_worker_id(db, job)
    if wid is None:
        raise HTTPException(status_code=400, detail="No assigned worker on this job")
    if user.id != job.customer_id and user.id != wid:
        raise HTTPException(status_code=403, detail="Not allowed to view this job's tracking")
    def site_dict() -> dict:
        return {
            "site_lat": float(job.site_lat) if job.site_lat is not None else None,
            "site_lng": float(job.site_lng) if job.site_lng is not None else None,
        }

    row = db.get(JobLiveLocation, job_id)
    if not row:
        return {
            "lat": None,
            "lng": None,
            "updated_at": None,
            "worker_id": str(wid),
            **site_dict(),
        }
    return {
        "lat": float(row.lat),
        "lng": float(row.lng),
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "worker_id": str(row.worker_id),
        **site_dict(),
    }


@router.post("/{job_id}/tracking")
def post_job_tracking(
    job_id: UUID,
    body: JobTrackingIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Assigned worker pushes GPS updates for this job only (live moving pin)."""
    _require_worker(user)
    job = db.get(Job, job_id)
    if not job or job.status not in ("in_progress", "pending_completion"):
        raise HTTPException(status_code=400, detail="Tracking only while job is in progress")
    wid = _assigned_worker_id(db, job)
    if wid is None or wid != user.id:
        raise HTTPException(status_code=403, detail="You are not the assigned worker for this job")
    row = db.get(JobLiveLocation, job_id)
    now = datetime.now(UTC)
    if row:
        row.lat = Decimal(str(body.lat))
        row.lng = Decimal(str(body.lng))
        row.updated_at = now
        row.worker_id = user.id
        db.add(row)
    else:
        db.add(
            JobLiveLocation(
                job_id=job_id,
                worker_id=user.id,
                lat=Decimal(str(body.lat)),
                lng=Decimal(str(body.lng)),
                updated_at=now,
            )
        )
    db.commit()
    return {"ok": True}


@router.patch("/{job_id}/site")
def patch_job_site(
    job_id: UUID,
    body: JobSiteIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Customer sets or updates the job-site GPS pin (used on the live map + driving route)."""
    _require_customer(user)
    job = db.get(Job, job_id)
    if not job or job.customer_id != user.id:
        raise HTTPException(status_code=403, detail="Not your job")
    if job.status not in ("open", "in_progress", "pending_completion"):
        raise HTTPException(status_code=400, detail="Job site can only be set while the job is open or in progress")
    job.site_lat = Decimal(str(body.lat))
    job.site_lng = Decimal(str(body.lng))
    db.add(job)
    db.commit()
    return {"ok": True, "site_lat": float(job.site_lat), "site_lng": float(job.site_lng)}


@router.get("/{job_id}")
def get_job(job_id: UUID, db: Session = Depends(get_db)):
    _expire_stale_jobs(db)
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    bids = db.execute(select(Bid).where(Bid.job_id == job_id).order_by(Bid.created_at.desc())).scalars().all()
    aw = _assigned_worker_id(db, job)
    return {
        "id": str(job.id),
        "customer_id": str(job.customer_id),
        "assigned_worker_id": str(aw) if aw else None,
        "assigned_worker": _assigned_worker_profile(db, job),
        "title": job.title,
        "description": job.description,
        "category": job.category,
        "country": job.country,
        "city": job.city,
        "area": job.area,
        "budget_min": job.budget_min,
        "budget_max": job.budget_max,
        "recommended_price": _recommended_price(db, job),
        "status": job.status,
        "accepted_bid_id": str(job.accepted_bid_id) if job.accepted_bid_id else None,
        "accepted_price_minor": job.accepted_price_minor,
        "platform_fee_minor": job.platform_fee_minor,
        "site_lat": float(job.site_lat) if job.site_lat is not None else None,
        "site_lng": float(job.site_lng) if job.site_lng is not None else None,
        "created_at": job.created_at.isoformat(),
        "expires_at": job.expires_at.isoformat() if job.expires_at else None,
        "matched_workers": _matched_worker_count(db, job) if job.status == "open" else 0,
        "bids": [
            {
                "id": str(b.id),
                "worker_id": str(b.worker_id),
                "amount": b.amount,
                "message": b.message,
                "eta": b.eta,
                "status": b.status,
                "created_at": b.created_at.isoformat(),
            }
            for b in bids
        ],
    }


@router.post("/{job_id}/bids")
def create_bid(
    job_id: UUID,
    body: BidCreateIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require_worker(user)
    refresh_profile_completed(db, user)
    if not user.profile_completed:
        raise HTTPException(status_code=400, detail=worker_profile_block_detail(db, user))
    if user.kyc_status == "rejected":
        raise HTTPException(
            status_code=403,
            detail="Your KYC was rejected. Update your documents and re-submit before bidding.",
        )
    job = db.get(Job, job_id)
    if not job or job.status != "open":
        raise HTTPException(status_code=400, detail="Job not open for bids")
    if job.expires_at and job.expires_at < datetime.now(UTC):
        job.status = "expired"
        db.add(job)
        db.commit()
        raise HTTPException(status_code=400, detail="This job request has expired")
    # The 10% platform fee is debited from the wallet when a bid is accepted, which
    # can leave a balance negative. Block further bids until the worker tops up.
    wallet = db.get(WorkerWallet, user.id)
    if wallet and wallet.balance_minor < 0:
        raise HTTPException(
            status_code=402,
            detail="Your wallet balance is negative. Top up your wallet to keep bidding.",
        )
    exists = db.execute(
        select(Bid).where(Bid.job_id == job_id, Bid.worker_id == user.id)
    ).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=409, detail="You already bid on this job")
    bid = Bid(job_id=job_id, worker_id=user.id, amount=body.amount, message=body.message, eta=body.eta)
    db.add(bid)
    db.commit()
    db.refresh(bid)
    return {"id": str(bid.id)}


@router.post("/{job_id}/accept/{bid_id}")
def accept_bid(
    job_id: UUID,
    bid_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require_customer(user)
    job = db.execute(select(Job).where(Job.id == job_id).with_for_update()).scalar_one_or_none()
    if not job or job.customer_id != user.id:
        raise HTTPException(status_code=403, detail="Not your job")
    if job.status != "open":
        raise HTTPException(status_code=400, detail="Job not open")
    bid = db.get(Bid, bid_id)
    if not bid or bid.job_id != job_id or bid.status != "pending":
        raise HTTPException(status_code=400, detail="Invalid bid")

    fee_rate = job.platform_fee_rate or Decimal("0.1")
    fee_minor = int((Decimal(bid.amount) * fee_rate).to_integral_value(rounding=ROUND_HALF_UP))
    price_minor = bid.amount

    db.execute(
        update(Bid).where(Bid.job_id == job_id, Bid.id != bid_id, Bid.status == "pending").values(status="rejected")
    )
    bid.status = "accepted"
    job.accepted_bid_id = bid.id
    job.accepted_price_minor = price_minor
    job.platform_fee_minor = fee_minor
    job.status = "in_progress"

    w = db.get(WorkerWallet, bid.worker_id)
    if not w:
        w = WorkerWallet(user_id=bid.worker_id, balance_minor=0)
        db.add(w)
        db.flush()
    w.balance_minor -= fee_minor
    db.add(
        WalletLedger(
            user_id=bid.worker_id,
            amount_minor=-fee_minor,
            entry_type="platform_fee",
            job_id=job.id,
            bid_id=bid.id,
            note="Platform fee on accepted bid",
        )
    )
    db.add(w)
    db.add(bid)
    db.add(job)
    db.commit()
    return {"ok": True, "platform_fee_minor": fee_minor, "accepted_price_minor": price_minor}


@router.post("/{job_id}/complete")
def complete_job(
    job_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Dual-confirm: the assigned worker marks work done, then the customer confirms.

    Neither side can unilaterally close a job — a worker can't self-certify
    completion (and collect a review) and a customer marking it done is treated as
    their own confirmation, so it finalizes immediately.
    """
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    wid = _assigned_worker_id(db, job)
    is_customer_owner = user.role == "customer" and job.customer_id == user.id
    is_assigned_worker = user.role == "worker" and wid == user.id
    if not is_customer_owner and not is_assigned_worker:
        raise HTTPException(status_code=403, detail="Not your job")

    if is_customer_owner and job.status in ("in_progress", "pending_completion"):
        job.status = "completed"
        _clear_job_tracking(db, job_id)
        db.add(job)
        db.commit()
        return {"ok": True, "status": job.status, "completed_by": user.role, "assigned_worker": _assigned_worker_profile(db, job)}

    if is_assigned_worker and job.status == "in_progress":
        job.status = "pending_completion"
        db.add(job)
        db.commit()
        return {"ok": True, "status": job.status, "completed_by": user.role, "assigned_worker": _assigned_worker_profile(db, job)}

    if is_assigned_worker and job.status == "pending_completion":
        raise HTTPException(status_code=400, detail="Already marked done — waiting for customer to confirm")

    raise HTTPException(status_code=400, detail="Job must be in progress")


@router.post("/{job_id}/cancel")
def cancel_job(
    job_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require_customer(user)
    job = db.execute(select(Job).where(Job.id == job_id).with_for_update()).scalar_one_or_none()
    if not job or job.customer_id != user.id:
        raise HTTPException(status_code=403, detail="Not your job")
    if job.status in ("completed", "cancelled"):
        raise HTTPException(status_code=400, detail="Cannot cancel")

    # If a bid was already accepted, the platform fee was charged to the worker's
    # wallet — cancelling after that point must refund it, or the worker eats a fee
    # for work that never happened.
    if job.status in ("in_progress", "pending_completion") and job.accepted_bid_id and job.platform_fee_minor:
        bid = db.get(Bid, job.accepted_bid_id)
        if bid:
            bid.status = "cancelled"
            db.add(bid)
            w = db.get(WorkerWallet, bid.worker_id)
            if not w:
                w = WorkerWallet(user_id=bid.worker_id, balance_minor=0)
            w.balance_minor += job.platform_fee_minor
            db.add(w)
            db.add(
                WalletLedger(
                    user_id=bid.worker_id,
                    amount_minor=job.platform_fee_minor,
                    entry_type="fee_refund",
                    job_id=job.id,
                    bid_id=bid.id,
                    note="Platform fee refunded — job cancelled after acceptance",
                )
            )

    _clear_job_tracking(db, job_id)
    job.status = "cancelled"
    db.add(job)
    db.commit()
    return {"ok": True}


@router.post("/{job_id}/repost")
def repost_job(
    job_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Re-broadcast an expired (or still-open) job for a fresh dispatch window."""
    _require_customer(user)
    job = db.get(Job, job_id)
    if not job or job.customer_id != user.id:
        raise HTTPException(status_code=403, detail="Not your job")
    if job.status not in ("open", "expired"):
        raise HTTPException(status_code=400, detail="Only open or expired jobs can be re-posted")
    job.status = "open"
    job.expires_at = datetime.now(UTC) + _dispatch_window()
    db.add(job)
    db.commit()
    db.refresh(job)
    return {
        "ok": True,
        "expires_at": job.expires_at.isoformat() if job.expires_at else None,
        "matched_workers": _matched_worker_count(db, job),
    }
