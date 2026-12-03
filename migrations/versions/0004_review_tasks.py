"""ai review task checkpoints

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-03
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS review_tasks (
            id VARCHAR(24) NOT NULL PRIMARY KEY,
            kind VARCHAR(48) NOT NULL,
            status VARCHAR(16) NOT NULL,
            fields JSON NOT NULL,
            result JSON NOT NULL,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_review_tasks_kind ON review_tasks (kind)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS review_tasks")
