"""Persist each account's daily AI allowance."""
from alembic import op

revision = "012_ai_daily_usage"
down_revision = "011_recruitment_vectors"


def upgrade():
    op.execute("""CREATE TABLE ai_daily_usage (
        user_id bigint PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        usage_day date NOT NULL,
        used integer NOT NULL CHECK (used > 0)
    )""")


def downgrade():
    op.execute("DROP TABLE ai_daily_usage")
