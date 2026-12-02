"""site walk review records

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-02
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS walk_reviews (
            id VARCHAR(24) NOT NULL PRIMARY KEY,
            walk_id VARCHAR(24) NOT NULL REFERENCES walks(id),
            status VARCHAR(16) NOT NULL,
            result JSON NOT NULL,
            revision INTEGER NOT NULL,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_walk_reviews_walk_id ON walk_reviews (walk_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS walk_reviews")
