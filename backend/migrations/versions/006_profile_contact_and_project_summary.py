"""Store an independent project summary and opt-in team contact information."""
from alembic import op

revision = "006_contact_project_summary"
down_revision = "005_recruitment_revisions"


def upgrade():
    op.execute("""
        ALTER TABLE projects ADD COLUMN summary text;
        ALTER TABLE profiles ADD COLUMN contact text;
        ALTER TABLE profiles ADD COLUMN share_contact boolean NOT NULL DEFAULT false,
            ADD CONSTRAINT profile_shared_contact_present CHECK (NOT share_contact OR contact IS NOT NULL);
    """)


def downgrade():
    op.execute("""
        ALTER TABLE profiles DROP COLUMN share_contact, DROP COLUMN contact;
        ALTER TABLE projects DROP COLUMN summary;
    """)
