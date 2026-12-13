"""Keep manual import dedupe while allowing distinct provider posting IDs."""
from alembic import op
import sqlalchemy as sa

revision = "0005_manual_dedupe_index"
down_revision = "0004_job_sources"
branch_labels = None
depends_on = None

def upgrade():
    op.drop_constraint("uq_job_owner_fingerprint", "jobs", type_="unique")
    op.create_index("uq_manual_job_owner_fingerprint", "jobs", ["user_id", "fingerprint"],
                    unique=True, postgresql_where=sa.text("external_id IS NULL AND source_id IS NULL"))

def downgrade():
    op.drop_index("uq_manual_job_owner_fingerprint", table_name="jobs")
    op.create_unique_constraint("uq_job_owner_fingerprint", "jobs", ["user_id", "fingerprint"])
