"""S3-compatible object storage for KYC documents.

Works with AWS S3 (leave ``S3_ENDPOINT_URL`` empty) or any S3 gateway such as MinIO
or Cloudinary's S3 API (set the endpoint + path-style). Objects are stored privately;
the API streams them back through an authenticated route, so the bucket is never
public. Swapping providers is purely a matter of the ``S3_*`` env vars.
"""

from __future__ import annotations

import logging
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class StorageNotConfigured(RuntimeError):
    """Raised when an upload is attempted but no bucket credentials are set."""


@lru_cache
def _client():
    s = get_settings()
    if not (s.S3_ACCESS_KEY_ID and s.S3_SECRET_ACCESS_KEY and s.S3_BUCKET):
        raise StorageNotConfigured(
            "Object storage is not configured. Set S3_BUCKET, S3_ACCESS_KEY_ID and "
            "S3_SECRET_ACCESS_KEY (and S3_ENDPOINT_URL for MinIO)."
        )
    return boto3.client(
        "s3",
        endpoint_url=s.S3_ENDPOINT_URL or None,
        region_name=s.S3_REGION,
        aws_access_key_id=s.S3_ACCESS_KEY_ID,
        aws_secret_access_key=s.S3_SECRET_ACCESS_KEY,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path" if s.S3_FORCE_PATH_STYLE else "auto"},
        ),
    )


def ensure_bucket() -> None:
    """Create the bucket if it does not exist (safe on every startup/upload)."""
    s = get_settings()
    client = _client()
    try:
        client.head_bucket(Bucket=s.S3_BUCKET)
    except ClientError:
        try:
            client.create_bucket(Bucket=s.S3_BUCKET)
        except ClientError:
            logger.exception("Could not create bucket %s", s.S3_BUCKET)
            raise


def put_object(key: str, data: bytes, content_type: str) -> str:
    """Store bytes at ``key`` and return the stored key (our stable reference)."""
    s = get_settings()
    ensure_bucket()
    _client().put_object(Bucket=s.S3_BUCKET, Key=key, Body=data, ContentType=content_type)
    return key


def get_object(key: str) -> tuple[bytes, str]:
    """Return ``(bytes, content_type)`` for a stored object."""
    s = get_settings()
    obj = _client().get_object(Bucket=s.S3_BUCKET, Key=key)
    return obj["Body"].read(), obj.get("ContentType", "application/octet-stream")


def storage_configured() -> bool:
    s = get_settings()
    return bool(s.S3_ACCESS_KEY_ID and s.S3_SECRET_ACCESS_KEY and s.S3_BUCKET)
