"""Rolling, pseudonymous counters shared by guest search endpoints."""
from alembic import op

revision = "015_guest_search"
down_revision = "014_account_ai_allowance"


def upgrade():
    op.execute("""CREATE TABLE guest_search_events (
        device bytea NOT NULL, network bytea NOT NULL, client_hint bytea NOT NULL,
        issued boolean NOT NULL, searched_at timestamptz NOT NULL DEFAULT clock_timestamp()
    )""")
    for key in ("device", "network", "searched_at"):
        op.execute(f"CREATE INDEX guest_search_{key} ON guest_search_events ({key})")


def downgrade():
    op.execute("DROP TABLE guest_search_events")
