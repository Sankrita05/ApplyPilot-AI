"""Manual job imports and explainable match records."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_jobs_matching"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("candidate_profiles", sa.Column("skills", postgresql.JSONB(), nullable=False, server_default="[]"))
    op.create_table("jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(250), nullable=False), sa.Column("company", sa.String(250), nullable=False),
        sa.Column("location", sa.String(250)), sa.Column("url", sa.String(2048)),
        sa.Column("description", sa.Text(), nullable=False), sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("requirements", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("source_type", sa.String(30), nullable=False, server_default="manual"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "fingerprint", name="uq_job_owner_fingerprint"))
    op.create_index("ix_jobs_user_id", "jobs", ["user_id"])
    op.create_table("job_match_scores",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("score", sa.Integer()), sa.Column("result", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("algorithm_version", sa.String(40), nullable=False, server_default="explicit_v1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "job_id", name="uq_match_user_job"))
    op.create_index("ix_job_match_scores_user_id", "job_match_scores", ["user_id"])
    op.create_index("ix_job_match_scores_job_id", "job_match_scores", ["job_id"])

def downgrade():
    op.drop_index("ix_job_match_scores_job_id", table_name="job_match_scores")
    op.drop_index("ix_job_match_scores_user_id", table_name="job_match_scores")
    op.drop_table("job_match_scores")
    op.drop_index("ix_jobs_user_id", table_name="jobs")
    op.drop_table("jobs")
    op.drop_column("candidate_profiles", "skills")
