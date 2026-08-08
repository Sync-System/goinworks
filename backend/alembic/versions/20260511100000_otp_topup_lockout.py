"""Phone OTP, manual wallet top-up requests, login lockout.

Revision ID: 20260511100000
Revises: 20260510090000
Create Date: 2026-05-11

Adds:
- phone_otps — short-lived registration verification codes.
- wallet_topup_requests — worker-submitted top-ups (JazzCash/Easypaisa/bank
  transfer) awaiting admin approval; the manual seam a real PSP webhook later
  plugs into.
- users.phone_verified_at / failed_login_count / locked_until — OTP + brute-force
  lockout bookkeeping.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260511100000"
down_revision: Union[str, None] = "20260510090000"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("phone_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "users", sa.Column("failed_login_count", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "phone_otps",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("phone", sa.Text(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False, server_default="register"),
        sa.Column("code_hash", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )
    op.create_index("ix_phone_otps_phone_purpose", "phone_otps", ["phone", "purpose"])

    op.create_table(
        "wallet_topup_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("provider_reference", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("admin_note", sa.Text(), nullable=True),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
    )
    op.create_index("ix_wallet_topup_requests_status", "wallet_topup_requests", ["status"])


def downgrade() -> None:
    op.drop_index("ix_wallet_topup_requests_status", table_name="wallet_topup_requests")
    op.drop_table("wallet_topup_requests")
    op.drop_index("ix_phone_otps_phone_purpose", table_name="phone_otps")
    op.drop_table("phone_otps")
    op.drop_column("users", "locked_until")
    op.drop_column("users", "failed_login_count")
    op.drop_column("users", "phone_verified_at")
