import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import get_db
from app.models import PhoneOtp, User, WorkerWallet
from app.schemas import LoginIn, OtpRequestIn, RegisterIn, TokenOut
from app.serialize import user_to_out
from app.sms import send_otp_sms

router = APIRouter(prefix="/auth", tags=["auth"])


def _norm_phone(p: str) -> str:
    """Digits-only identity for MVP (Pakistan-first; extend for E.164 worldwide)."""
    return "".join(c for c in p if c.isdigit())


def _hash_otp(phone: str, code: str) -> str:
    # Not a password — a short, time-boxed numeric code. SHA-256 is enough to keep
    # it out of plaintext at rest without bcrypt's cost for a 10-minute secret.
    return hashlib.sha256(f"{phone}:{code}".encode("utf-8")).hexdigest()


@router.post("/otp/request")
def request_otp(body: OtpRequestIn, db: Session = Depends(get_db)):
    phone = _norm_phone(body.phone)
    s = get_settings()
    now = datetime.now(UTC)

    last = db.execute(
        select(PhoneOtp)
        .where(PhoneOtp.phone == phone, PhoneOtp.purpose == body.purpose)
        .order_by(PhoneOtp.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if last and last.created_at and (now - last.created_at) < timedelta(seconds=s.OTP_REQUEST_COOLDOWN_SECONDS):
        wait = s.OTP_REQUEST_COOLDOWN_SECONDS - int((now - last.created_at).total_seconds())
        raise HTTPException(status_code=429, detail=f"Please wait {wait}s before requesting another code")

    code = f"{secrets.randbelow(1_000_000):06d}"
    otp = PhoneOtp(
        phone=phone,
        purpose=body.purpose,
        code_hash=_hash_otp(phone, code),
        expires_at=now + timedelta(minutes=s.OTP_TTL_MINUTES),
    )
    db.add(otp)
    db.commit()
    send_otp_sms(phone, code)
    return {"ok": True, "expires_in_minutes": s.OTP_TTL_MINUTES}


def _verify_and_consume_otp(db: Session, phone: str, purpose: str, code: str) -> None:
    s = get_settings()
    now = datetime.now(UTC)
    otp = db.execute(
        select(PhoneOtp)
        .where(PhoneOtp.phone == phone, PhoneOtp.purpose == purpose, PhoneOtp.consumed_at.is_(None))
        .order_by(PhoneOtp.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if not otp or otp.expires_at < now:
        raise HTTPException(status_code=400, detail="Request a new verification code")
    if otp.attempts >= s.OTP_MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Too many attempts — request a new code")
    if otp.code_hash != _hash_otp(phone, code):
        otp.attempts += 1
        db.add(otp)
        db.commit()
        raise HTTPException(status_code=400, detail="Incorrect verification code")
    otp.consumed_at = now
    db.add(otp)


@router.post("/register")
def register(body: RegisterIn, db: Session = Depends(get_db)):
    phone = _norm_phone(body.phone)
    exists = db.execute(select(User).where(User.phone == phone)).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=409, detail="Phone already registered")

    _verify_and_consume_otp(db, phone, "register", body.otp_code.strip())

    now = datetime.now(UTC)
    user = User(
        phone=phone,
        password_hash=hash_password(body.password),
        full_name=body.full_name.strip(),
        role=body.role,
        country="PK",
        profile_completed=False,
        phone_verified_at=now,
    )
    db.add(user)
    db.flush()
    if body.role == "worker":
        db.add(WorkerWallet(user_id=user.id, balance_minor=0))
    db.commit()
    db.refresh(user)
    token = create_access_token(str(user.id), {"role": user.role})
    return {"access_token": token, "token_type": "bearer", "user": user_to_out(user, db)}


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    phone = _norm_phone(body.phone)
    s = get_settings()
    now = datetime.now(UTC)
    user = db.execute(select(User).where(User.phone == phone)).scalar_one_or_none()

    # Same generic error whether the phone doesn't exist or the password is wrong,
    # so login can't be used to enumerate registered numbers.
    invalid = HTTPException(status_code=401, detail="Invalid phone or password")

    if user and user.locked_until and user.locked_until > now:
        retry_minutes = max(1, int((user.locked_until - now).total_seconds() // 60) + 1)
        raise HTTPException(
            status_code=423,
            detail=f"Too many failed attempts. Try again in {retry_minutes} minute(s).",
        )

    if not user or not verify_password(body.password, user.password_hash):
        if user:
            user.failed_login_count = (user.failed_login_count or 0) + 1
            if user.failed_login_count >= s.LOGIN_MAX_ATTEMPTS:
                user.locked_until = now + timedelta(minutes=s.LOGIN_LOCKOUT_MINUTES)
                user.failed_login_count = 0
            db.add(user)
            db.commit()
        raise invalid

    if user.failed_login_count or user.locked_until:
        user.failed_login_count = 0
        user.locked_until = None
        db.add(user)
        db.commit()

    token = create_access_token(str(user.id), {"role": user.role})
    return TokenOut(access_token=token)
