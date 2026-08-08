"""Widen status/type CHECK constraints for values added by dispatch expiry,
dual-confirm completion, and fee refunds.

Revision ID: 20260511110000
Revises: 20260511100000
Create Date: 2026-05-11

The original constraints predate `expired` and `pending_completion` job statuses,
`cancelled` bid status, and `fee_refund` ledger entries — without this, the lazy
expiry sweep, dual-confirm completion, and cancel-refund all fail at the DB layer
with a CheckViolation (caught by the new test suite, not by hand-testing, since
those specific state transitions were never exercised end-to-end before).
"""

from typing import Sequence, Union

from alembic import op

revision: str = "20260511110000"
down_revision: Union[str, None] = "20260511100000"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("jobs_status_check", "jobs", type_="check")
    op.create_check_constraint(
        "jobs_status_check",
        "jobs",
        "status IN ('open','in_progress','pending_completion','completed','cancelled','expired')",
    )
    op.drop_constraint("bids_status_check", "bids", type_="check")
    op.create_check_constraint(
        "bids_status_check",
        "bids",
        "status IN ('pending','accepted','rejected','cancelled')",
    )
    op.drop_constraint("wallet_ledger_type_check", "wallet_ledger", type_="check")
    op.create_check_constraint(
        "wallet_ledger_type_check",
        "wallet_ledger",
        "entry_type IN ('topup','platform_fee','boost','adjustment','fee_refund')",
    )


def downgrade() -> None:
    op.drop_constraint("wallet_ledger_type_check", "wallet_ledger", type_="check")
    op.create_check_constraint(
        "wallet_ledger_type_check",
        "wallet_ledger",
        "entry_type IN ('topup','platform_fee','boost','adjustment')",
    )
    op.drop_constraint("bids_status_check", "bids", type_="check")
    op.create_check_constraint(
        "bids_status_check",
        "bids",
        "status IN ('pending','accepted','rejected')",
    )
    op.drop_constraint("jobs_status_check", "jobs", type_="check")
    op.create_check_constraint(
        "jobs_status_check",
        "jobs",
        "status IN ('open','in_progress','completed','cancelled')",
    )
