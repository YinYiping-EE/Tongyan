"""Track accounts suspended by a platform administrator."""
from alembic import op

revision = "013_admin_account_status"
down_revision = "012_ai_daily_usage"


def upgrade():
    op.execute("ALTER TABLE users ADD COLUMN suspended_at timestamptz")


def downgrade():
    op.execute("ALTER TABLE users DROP COLUMN suspended_at")
