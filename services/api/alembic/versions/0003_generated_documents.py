"""Job-linked generated resumes, cover letters, and answer drafts."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_generated_documents"
down_revision = "0002_jobs_matching"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("tailored_resumes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_resume_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("docx_key", sa.String(500), nullable=False), sa.Column("pdf_key", sa.String(500), nullable=False),
        sa.Column("latex_key", sa.String(500), nullable=False), sa.Column("comparison", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("content_hash", sa.String(64), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    for name in ("user_id", "job_id"):
        op.create_index(f"ix_tailored_resumes_{name}", "tailored_resumes", [name])
    op.create_table("cover_letters",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_resume_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("content", sa.Text(), nullable=False), sa.Column("tone", sa.String(30), nullable=False, server_default="professional"),
        sa.Column("provenance", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    for name in ("user_id", "job_id"):
        op.create_index(f"ix_cover_letters_{name}", "cover_letters", [name])
    op.create_table("application_answers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("question", sa.Text(), nullable=False), sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("source_facts", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("needs_candidate_input", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("verified_by_user_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    for name in ("user_id", "job_id"):
        op.create_index(f"ix_application_answers_{name}", "application_answers", [name])

def downgrade():
    for name in ("user_id", "job_id"):
        op.drop_index(f"ix_application_answers_{name}", table_name="application_answers")
    op.drop_table("application_answers")
    for name in ("user_id", "job_id"):
        op.drop_index(f"ix_cover_letters_{name}", table_name="cover_letters")
    op.drop_table("cover_letters")
    for name in ("user_id", "job_id"):
        op.drop_index(f"ix_tailored_resumes_{name}", table_name="tailored_resumes")
    op.drop_table("tailored_resumes")
