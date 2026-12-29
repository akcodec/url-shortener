"""Index click events by short code and click time."""

from alembic import op

revision = "a37e51c93bf2"
down_revision = "d748f79c3021"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "idx_click_events_short_code_clicked_at",
        "click_events",
        ["short_code", "clicked_at"],
        postgresql_using="btree",
    )


def downgrade():
    op.drop_index("idx_click_events_short_code_clicked_at", table_name="click_events")
