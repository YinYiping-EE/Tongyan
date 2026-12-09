"""Keep a receipt for each confirmed task batch."""
from alembic import op

revision = "009_task_batches"
down_revision = "008_resource_link_status"


def upgrade():
    op.execute("""CREATE TABLE task_batches (
        project_id bigint NOT NULL REFERENCES projects(id),
        request_id uuid NOT NULL,
        request_digest text NOT NULL,
        task_ids bigint[] NOT NULL,
        PRIMARY KEY (project_id, request_id)
    )""")


def downgrade():
    op.execute("DROP TABLE task_batches")
