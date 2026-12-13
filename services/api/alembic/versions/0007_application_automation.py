"""Application records, automation checkpoints, and encrypted browser sessions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0007_application_automation"
down_revision = "0006_job_open_state"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("applications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tailored_resume_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("tailored_resumes.id", ondelete="SET NULL")),
        sa.Column("cover_letter_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("cover_letters.id", ondelete="SET NULL")),
        sa.Column("status", sa.String(40), nullable=False, server_default="discovered"),
        sa.Column("mode", sa.String(30), nullable=False, server_default="prepare"),
        sa.Column("form_snapshot", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "job_id", name="uq_application_user_job"))
    for column in ("user_id", "job_id"):
        op.create_index(f"ix_applications_{column}", "applications", [column])
    op.create_table("application_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("application_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(60), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_application_events_application_id", "application_events", ["application_id"])
    op.create_table("automation_tasks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("application_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("state", sa.String(40), nullable=False, server_default="queued"),
        sa.Column("checkpoint", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("form_snapshot", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("screenshot_key", sa.String(500)), sa.Column("error_code", sa.String(60)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_automation_tasks_application_id", "automation_tasks", ["application_id"])
    op.create_table("browser_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("application_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("origin", sa.String(255), nullable=False), sa.Column("encrypted_state", sa.LargeBinary(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.add_column("application_answers", sa.Column("application_id", postgresql.UUID(as_uuid=True),
        sa.ForeignKey("applications.id", ondelete="CASCADE")))
    op.create_index("ix_application_answers_application_id", "application_answers", ["application_id"])

def downgrade():
    op.drop_index("ix_application_answers_application_id", table_name="application_answers")
    op.drop_column("application_answers", "application_id")
    op.drop_table("browser_sessions")
    op.drop_index("ix_automation_tasks_application_id", table_name="automation_tasks")
    op.drop_table("automation_tasks")
    op.drop_index("ix_application_events_application_id", table_name="application_events")
    op.drop_table("application_events")
    for column in ("user_id", "job_id"):
        op.drop_index(f"ix_applications_{column}", table_name="applications")
    op.drop_table("applications")
