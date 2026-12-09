"""Track reported or reviewed availability of team resource links."""
from alembic import op

revision = "008_resource_link_status"
down_revision = "007_recruitment_event_index"


def upgrade():
    op.execute("""
        ALTER TABLE team_resources ADD COLUMN link_status text NOT NULL DEFAULT 'unchecked'
            CHECK (link_status IN ('unchecked', 'reported', 'working', 'broken'))
    """)


def downgrade():
    op.execute("ALTER TABLE team_resources DROP COLUMN link_status")
