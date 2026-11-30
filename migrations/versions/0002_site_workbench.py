"""site walk workbench tables

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-30
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS walks (
            id VARCHAR(24) NOT NULL PRIMARY KEY,
            name VARCHAR(120) NOT NULL,
            site VARCHAR(160) NOT NULL,
            scheduled_on VARCHAR(10) NOT NULL,
            status VARCHAR(16) NOT NULL,
            revision INTEGER NOT NULL,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS locations (
            id VARCHAR(24) NOT NULL PRIMARY KEY,
            walk_id VARCHAR(24) NOT NULL REFERENCES walks(id),
            code VARCHAR(8) NOT NULL,
            name VARCHAR(80) NOT NULL,
            floor VARCHAR(20) NOT NULL,
            sort INTEGER NOT NULL,
            created_at DATETIME NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_locations_walk_id ON locations (walk_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS punch_items (
            id VARCHAR(24) NOT NULL PRIMARY KEY,
            walk_id VARCHAR(24) NOT NULL REFERENCES walks(id),
            location_id VARCHAR(24) REFERENCES locations(id),
            title VARCHAR(120) NOT NULL,
            description TEXT NOT NULL,
            category VARCHAR(20) NOT NULL,
            severity VARCHAR(12) NOT NULL,
            owner VARCHAR(60) NOT NULL,
            status VARCHAR(16) NOT NULL,
            location_note VARCHAR(200) NOT NULL,
            before_photo VARCHAR(120) NOT NULL,
            after_photo VARCHAR(120) NOT NULL,
            revision INTEGER NOT NULL,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_punch_items_walk_id ON punch_items (walk_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_punch_items_location_id ON punch_items (location_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_punch_items_status ON punch_items (status)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS inspection_events (
            id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
            item_id VARCHAR(24) NOT NULL REFERENCES punch_items(id),
            kind VARCHAR(16) NOT NULL,
            result VARCHAR(16) NOT NULL,
            note VARCHAR(300) NOT NULL,
            evidence_photo VARCHAR(120) NOT NULL,
            inspector VARCHAR(60) NOT NULL,
            created_at DATETIME NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_inspection_events_item_id ON inspection_events (item_id)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS media_assets (
            id VARCHAR(32) NOT NULL PRIMARY KEY,
            item_id VARCHAR(24) REFERENCES punch_items(id),
            phase VARCHAR(16) NOT NULL,
            file_name VARCHAR(120) NOT NULL,
            thumb_name VARCHAR(120) NOT NULL,
            source VARCHAR(16) NOT NULL,
            sha256 VARCHAR(64) NOT NULL,
            width INTEGER NOT NULL,
            height INTEGER NOT NULL,
            byte_size INTEGER NOT NULL,
            original_name VARCHAR(160) NOT NULL,
            created_at DATETIME NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_media_assets_item_id ON media_assets (item_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_media_assets_phase ON media_assets (phase)")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS assistant_drafts (
            id VARCHAR(24) NOT NULL PRIMARY KEY,
            fields JSON NOT NULL,
            note TEXT NOT NULL,
            model_label VARCHAR(80) NOT NULL,
            created_at DATETIME NOT NULL
        )
        """
    )


def downgrade() -> None:
    for table in ("assistant_drafts", "media_assets", "inspection_events", "punch_items", "locations", "walks"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
