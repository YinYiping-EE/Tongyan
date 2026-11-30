"""Allow individual accounts to override the system's daily AI limit."""
from alembic import op

revision = "014_account_ai_allowance"
down_revision = "013_admin_account_status"


def upgrade():
    op.execute("""ALTER TABLE users ADD COLUMN ai_daily_limit integer
        CHECK (ai_daily_limit BETWEEN 0 AND 10000)""")


def downgrade():
    op.execute("ALTER TABLE users DROP COLUMN ai_daily_limit")
