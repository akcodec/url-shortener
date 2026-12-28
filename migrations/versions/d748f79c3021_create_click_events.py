"""Create click_events."""

from alembic import op
import sqlalchemy as sa

revision = "d748f79c3021"
down_revision = "b6f87f028cec"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "click_events",
        sa.Column("event_id", sa.UUID(), primary_key=True),
        sa.Column("short_code", sa.String(7), nullable=False),
        sa.Column("clicked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("referrer_domain", sa.Text()),
        sa.Column("user_agent", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
    )
    op.create_index("ix_click_events_short_code", "click_events", ["short_code"])


def downgrade():
    op.drop_table("click_events")
