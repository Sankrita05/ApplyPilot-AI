"""Track open status and last successful provider sighting."""
from alembic import op
import sqlalchemy as sa

revision = "0006_job_open_state"
down_revision = "0005_manual_dedupe_index"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("jobs", sa.Column("is_open", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("jobs", sa.Column("last_seen_at", sa.DateTime(timezone=True)))
    op.create_index("ix_jobs_is_open", "jobs", ["is_open"])

def downgrade():
    op.drop_index("ix_jobs_is_open", table_name="jobs")
    op.drop_column("jobs", "last_seen_at")
    op.drop_column("jobs", "is_open")
