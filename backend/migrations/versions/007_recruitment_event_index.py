"""Index the owner-visible recruitment activity timeline."""
from alembic import op

revision = "007_recruitment_event_index"
down_revision = "006_contact_project_summary"


def upgrade():
    op.execute("CREATE INDEX recruitment_events_project_id ON recruitment_events (project_id, id DESC)")


def downgrade():
    op.execute("DROP INDEX recruitment_events_project_id")
