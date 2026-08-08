"""Document uploads (KYC identity + police character certificate).

Files go to S3-compatible object storage (see ``app.storage``) under a per-user key
and are streamed back through an authenticated route so KYC documents are never
world-readable: only the owning worker or an admin can view them.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.deps import get_current_user
from app.models import User
from app.storage import StorageNotConfigured, get_object, put_object

router = APIRouter(prefix="/uploads", tags=["uploads"])

_EXT_BY_TYPE = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "application/pdf": "pdf",
}


def _read_validated(file: UploadFile) -> tuple[bytes, str]:
    content_type = (file.content_type or "").lower().split(";")[0].strip()
    if content_type not in _EXT_BY_TYPE:
        raise HTTPException(
            status_code=415,
            detail="Only JPG, PNG, WEBP images or PDF documents are accepted",
        )
    data = file.file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty file")
    limit = get_settings().UPLOAD_MAX_BYTES
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"File too large (max {limit // (1024 * 1024)} MB)")
    return data, content_type


def _store(prefix: str, user_id, file: UploadFile) -> str:
    data, content_type = _read_validated(file)
    ext = _EXT_BY_TYPE[content_type]
    key = f"{prefix}/{user_id}/{uuid.uuid4().hex}.{ext}"
    try:
        return put_object(key, data, content_type)
    except StorageNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/kyc")
def upload_kyc_document(
    file: UploadFile,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Worker uploads a KYC document (CNIC photo or police certificate). Returns its key."""
    if user.role != "worker":
        raise HTTPException(status_code=403, detail="Only workers upload KYC documents")
    key = _store("kyc", user.id, file)
    return {"key": key}


@router.post("/avatar")
def upload_avatar(
    file: UploadFile,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    key = _store("avatar", user.id, file)
    return {"key": key}


@router.get("/file/{key:path}")
def get_file(
    key: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Stream a stored object. KYC files are restricted to the owner or an admin."""
    parts = key.split("/")
    if len(parts) < 3 or parts[0] not in ("kyc", "avatar"):
        raise HTTPException(status_code=404, detail="Not found")
    owner_id = parts[1]
    if parts[0] == "kyc" and user.role != "admin" and str(user.id) != owner_id:
        raise HTTPException(status_code=403, detail="Not allowed to view this document")
    try:
        data, content_type = get_object(key)
    except StorageNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — treat any storage miss as 404
        raise HTTPException(status_code=404, detail="File not found") from exc
    return Response(content=data, media_type=content_type, headers={"Cache-Control": "private, max-age=300"})
