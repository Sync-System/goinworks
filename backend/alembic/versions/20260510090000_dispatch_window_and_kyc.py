"""Dispatch window (job auto-expiry) + worker KYC (police certificate & verification).

Revision ID: 20260510090000
Revises: 20260509150000
Create Date: 2026-05-10

Adds:
- jobs.expires_at — end of the live broadcast window; open jobs past this
  are swept to status='expired'.
- users KYC columns — police character certificate URL + a verification state an
  admin can approve/reject (CNIC number/photo already existed).
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20260510090000"
down_revision: Union[str, None] = "20260509150000"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column("users", sa.Column("police_certificate_url", sa.Text(), nullable=True))
    op.add_column(
        "users",
        sa.Column("kyc_status", sa.Text(), nullable=False, server_default="unverified"),
    )
    op.add_column("users", sa.Column("kyc_submitted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("kyc_reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("kyc_reviewed_by", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("users", sa.Column("kyc_rejection_reason", sa.Text(), nullable=True))

    # Backfill: existing open jobs get a fresh 10-minute window from now so nothing
    # is retroactively expired on first deploy.
    op.execute("UPDATE jobs SET expires_at = now() + interval '10 minutes' WHERE status = 'open' AND expires_at IS NULL")


def downgrade() -> None:
    op.drop_column("users", "kyc_rejection_reason")
    op.drop_column("users", "kyc_reviewed_by")
    op.drop_column("users", "kyc_reviewed_at")
    op.drop_column("users", "kyc_submitted_at")
    op.drop_column("users", "kyc_status")
    op.drop_column("users", "police_certificate_url")
    op.drop_column("jobs", "expires_at")
