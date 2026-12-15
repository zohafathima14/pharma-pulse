"""phase8_expiry_urgent_threshold

Revision ID: 6794cecee5b0
Revises: 74f7dd43ac35
Create Date: 2026-12-14 11:45:02.101306
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6794cecee5b0"
down_revision: str | Sequence[str] | None = "74f7dd43ac35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add expiry_urgent_days column and threshold ordering constraints."""
    with op.batch_alter_table("pharmacy_settings", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "expiry_urgent_days",
                sa.Integer(),
                nullable=False,
                server_default="7",
            )
        )
        batch_op.create_check_constraint(
            batch_op.f("ck_pharmacy_settings_urgent_days_positive"),
            "expiry_urgent_days > 0",
        )
        batch_op.create_check_constraint(
            batch_op.f("ck_pharmacy_settings_urgent_lte_critical_days"),
            "expiry_urgent_days <= expiry_critical_days",
        )


def downgrade() -> None:
    """Remove expiry_urgent_days column and its constraints."""
    with op.batch_alter_table("pharmacy_settings", schema=None) as batch_op:
        batch_op.drop_constraint(
            batch_op.f("ck_pharmacy_settings_urgent_lte_critical_days"),
            type_="check",
        )
        batch_op.drop_constraint(
            batch_op.f("ck_pharmacy_settings_urgent_days_positive"),
            type_="check",
        )
        batch_op.drop_column("expiry_urgent_days")
