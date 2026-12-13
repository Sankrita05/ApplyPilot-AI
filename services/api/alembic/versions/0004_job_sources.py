"""Company job board source records and provider metadata."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004_job_sources"
down_revision = "0003_generated_documents"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("job_sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(30), nullable=False), sa.Column("board_token", sa.String(200), nullable=False),
        sa.Column("display_name", sa.String(250), nullable=False), sa.Column("region", sa.String(10), nullable=False, server_default="global"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_sync_at", sa.DateTime(timezone=True)), sa.Column("last_error_code", sa.String(40)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "provider", "board_token", name="uq_job_source_owner_board"))
    op.create_index("ix_job_sources_user_id", "job_sources", ["user_id"])
    op.add_column("jobs", sa.Column("external_id", sa.String(255)))
    op.add_column("jobs", sa.Column("source_id", postgresql.UUID(as_uuid=True),
                                     sa.ForeignKey("job_sources.id", ondelete="SET NULL")))
    op.add_column("jobs", sa.Column("workplace_type", sa.String(30)))
    op.add_column("jobs", sa.Column("employment_type", sa.String(60)))
    op.add_column("jobs", sa.Column("posted_at", sa.DateTime(timezone=True)))
    op.create_index("ix_jobs_source_id", "jobs", ["source_id"])
    op.create_unique_constraint("uq_jobs_source_external", "jobs", ["source_id", "external_id"])

def downgrade():
    op.drop_constraint("uq_jobs_source_external", "jobs", type_="unique")
    op.drop_index("ix_jobs_source_id", table_name="jobs")
    for column in ("posted_at", "employment_type", "workplace_type", "source_id", "external_id"):
        op.drop_column("jobs", column)
    op.drop_index("ix_job_sources_user_id", table_name="job_sources")
    op.drop_table("job_sources")
