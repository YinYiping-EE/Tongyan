"""Persist profiles, bookmarks and the verified team formation workflow."""
from alembic import op

revision = "002_team_formation"
down_revision = "001_recruitment"


def upgrade():
    op.execute("""
        ALTER TABLE projects DROP CONSTRAINT projects_status_check,
            ADD CONSTRAINT projects_status_check CHECK (status IN ('draft','published','paused','ended')),
            ADD COLUMN hidden_at timestamptz;
        ALTER TABLE recruitment_roles ADD UNIQUE (project_id, id);

        CREATE TABLE profiles (
            user_id bigint PRIMARY KEY REFERENCES users,
            display_name text NOT NULL,
            skills text[] NOT NULL,
            interest text NOT NULL,
            weekly_hours double precision NOT NULL CHECK (weekly_hours BETWEEN 0.5 AND 40),
            experience text NOT NULL DEFAULT '',
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE favorites (
            user_id bigint REFERENCES users,
            project_id bigint REFERENCES projects,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (user_id, project_id)
        );
        CREATE TABLE applications (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            applicant_id bigint NOT NULL REFERENCES users,
            project_id bigint NOT NULL REFERENCES projects,
            role_id bigint NOT NULL,
            intent text NOT NULL CHECK (char_length(intent) BETWEEN 20 AND 1000),
            weekly_hours double precision NOT NULL CHECK (weekly_hours BETWEEN 0.5 AND 40),
            profile_snapshot jsonb NOT NULL,
            status text NOT NULL DEFAULT 'pending_review' CHECK (status IN (
                'pending_review','awaiting_confirmation','joined','rejected','withdrawn','expired')),
            reason text,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (project_id, role_id) REFERENCES recruitment_roles(project_id, id),
            UNIQUE (id, project_id, role_id, applicant_id)
        );
        CREATE UNIQUE INDEX one_active_application ON applications(applicant_id, project_id)
            WHERE status IN ('pending_review','awaiting_confirmation');
        CREATE INDEX project_applications ON applications(project_id, id DESC);
        CREATE TABLE invitations (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            application_id bigint UNIQUE NOT NULL REFERENCES applications,
            sender_id bigint NOT NULL REFERENCES users,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            expires_at timestamptz NOT NULL,
            responded_at timestamptz,
            UNIQUE (id, application_id)
        );
        CREATE TABLE memberships (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            project_id bigint NOT NULL REFERENCES projects,
            user_id bigint NOT NULL REFERENCES users,
            role_id bigint,
            application_id bigint,
            invitation_id bigint UNIQUE,
            joined_at timestamptz NOT NULL DEFAULT now(),
            left_at timestamptz,
            CHECK ((role_id IS NULL AND application_id IS NULL AND invitation_id IS NULL)
                OR (role_id IS NOT NULL AND application_id IS NOT NULL AND invitation_id IS NOT NULL)),
            FOREIGN KEY (application_id, project_id, role_id, user_id)
                REFERENCES applications(id, project_id, role_id, applicant_id),
            FOREIGN KEY (invitation_id, application_id) REFERENCES invitations(id, application_id)
        );
        CREATE UNIQUE INDEX one_active_membership ON memberships(project_id, user_id)
            WHERE left_at IS NULL;
        CREATE INDEX active_role_members ON memberships(role_id) WHERE left_at IS NULL;
        INSERT INTO memberships(project_id, user_id)
            SELECT id, owner_id FROM projects WHERE status = 'published';

        CREATE TABLE recruitment_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            project_id bigint NOT NULL REFERENCES projects,
            actor_id bigint NOT NULL REFERENCES users,
            application_id bigint REFERENCES applications,
            action text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
    """)


def downgrade():
    op.execute("""
        DROP TABLE recruitment_events, memberships, invitations, applications, favorites, profiles;
        UPDATE projects SET status='published' WHERE status IN ('paused','ended');
        ALTER TABLE projects DROP COLUMN hidden_at, DROP CONSTRAINT projects_status_check,
            ADD CONSTRAINT projects_status_check CHECK (status IN ('draft','published'));
        ALTER TABLE recruitment_roles DROP CONSTRAINT recruitment_roles_project_id_id_key;
    """)
