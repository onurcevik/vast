"""add_source_type_check

Revision ID: 5e7b2f3c9d10
Revises: 138ab8e44efe
Create Date: 2026-04-13 13:20:00.000000
"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5e7b2f3c9d10"
down_revision: Union[str, Sequence[str], None] = "138ab8e44efe"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.create_check_constraint(
            "ck_jobs_source_type", "source_type IN ('upload', 'url')"
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.drop_constraint("ck_jobs_source_type", type_="check")
