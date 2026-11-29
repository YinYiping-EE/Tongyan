"""Add tasks, dependency edges, history and private resource links."""
from alembic import op

revision = "003_team_workspace"
down_revision = "002_team_formation"


def upgrade():
    op.execute("""
        CREATE TABLE team_tasks (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            project_id bigint NOT NULL REFERENCES projects,
            assignee_membership_id bigint REFERENCES memberships,
            title text NOT NULL,
            deliverable text NOT NULL,
            criteria text NOT NULL,
            deadline timestamptz NOT NULL,
            status text NOT NULL DEFAULT 'todo' CHECK (status IN (
                'todo','in_progress','awaiting_review','completed')),
            output_url text,
            version integer NOT NULL DEFAULT 1,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE(project_id, id)
        );
        CREATE INDEX tasks_by_team ON team_tasks(project_id, id);
        CREATE TABLE task_dependencies (
            project_id bigint NOT NULL,
            task_id bigint NOT NULL,
            prerequisite_id bigint NOT NULL CHECK (task_id <> prerequisite_id),
            PRIMARY KEY(task_id, prerequisite_id),
            FOREIGN KEY(project_id, task_id) REFERENCES team_tasks(project_id, id),
            FOREIGN KEY(project_id, prerequisite_id) REFERENCES team_tasks(project_id, id)
        );
        CREATE TABLE task_history (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            task_id bigint NOT NULL REFERENCES team_tasks,
            actor_id bigint NOT NULL REFERENCES users,
            action text NOT NULL,
            before_state jsonb,
            after_state jsonb NOT NULL,
            note text,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX task_history_by_task ON task_history(task_id, id);
        CREATE TABLE team_resources (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            project_id bigint NOT NULL REFERENCES projects,
            author_id bigint NOT NULL REFERENCES users,
            name text NOT NULL,
            url text NOT NULL,
            description text NOT NULL,
            version integer NOT NULL DEFAULT 1,
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX resources_by_team ON team_resources(project_id, id);
    """)


def downgrade():
    op.execute("DROP TABLE team_resources, task_history, task_dependencies, team_tasks")
