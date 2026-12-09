"""Create the invitation, session, project and role records."""
from alembic import op

revision = "001_recruitment"
down_revision = None

def upgrade():
    op.execute("""
        CREATE TABLE signup_codes (digest text PRIMARY KEY, used_at timestamptz);
        CREATE TABLE users (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            username text UNIQUE NOT NULL, password_hash text NOT NULL,
            failures integer NOT NULL DEFAULT 0, locked_until timestamptz);
        CREATE TABLE sessions (id uuid PRIMARY KEY, user_id bigint NOT NULL REFERENCES users,
            expires_at timestamptz NOT NULL);
        CREATE TABLE projects (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            owner_id bigint NOT NULL REFERENCES users, title text NOT NULL, category text NOT NULL,
            direction text NOT NULL, goal text NOT NULL, expected_output text NOT NULL,
            starts_at timestamptz NOT NULL, ends_at timestamptz NOT NULL, deadline timestamptz NOT NULL,
            status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','published')),
            CHECK (starts_at < ends_at AND deadline <= ends_at));
        CREATE TABLE recruitment_roles (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            project_id bigint NOT NULL REFERENCES projects ON DELETE CASCADE,
            name text NOT NULL, capacity integer NOT NULL CHECK (capacity BETWEEN 1 AND 20),
            min_hours double precision NOT NULL CHECK (min_hours BETWEEN 0.5 AND 40),
            accepts_beginners boolean NOT NULL, prerequisites text NOT NULL, responsibilities text NOT NULL,
            required_skills text[] NOT NULL DEFAULT '{}');
        CREATE INDEX roles_project ON recruitment_roles(project_id);
        CREATE INDEX projects_listing ON projects(status, deadline);
    """)

def downgrade():
    op.execute("DROP TABLE recruitment_roles, projects, sessions, users, signup_codes")
