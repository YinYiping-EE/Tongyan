"""Queue and cache embeddings for the current public recruitment roles."""
from alembic import op


revision = "011_recruitment_vectors"
down_revision = "010_knowledge_index"


def upgrade():
    op.execute("""
        CREATE TABLE recruitment_role_vectors (
            role_id bigint PRIMARY KEY,
            project_id bigint NOT NULL,
            revision integer NOT NULL CHECK (revision > 0),
            embedding real[] NOT NULL CHECK (cardinality(embedding) = 256),
            FOREIGN KEY (project_id, role_id) REFERENCES recruitment_roles (project_id, id) ON DELETE CASCADE
        );
        CREATE INDEX recruitment_vectors_project ON recruitment_role_vectors (project_id);

        CREATE TABLE recruitment_index_jobs (
            role_id bigint PRIMARY KEY,
            project_id bigint NOT NULL,
            revision integer NOT NULL CHECK (revision > 0),
            ready_at timestamptz NOT NULL DEFAULT now(),
            attempts integer NOT NULL DEFAULT 0,
            lease_token uuid,
            lease_until timestamptz,
            CHECK ((lease_token IS NULL) = (lease_until IS NULL)),
            FOREIGN KEY (project_id, role_id) REFERENCES recruitment_roles (project_id, id) ON DELETE CASCADE
        );
        CREATE INDEX recruitment_jobs_ready ON recruitment_index_jobs (ready_at, role_id);
        CREATE INDEX recruitment_jobs_project ON recruitment_index_jobs (project_id);

        CREATE FUNCTION refresh_recruitment_index() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            DELETE FROM recruitment_role_vectors WHERE project_id = NEW.id;
            DELETE FROM recruitment_index_jobs WHERE project_id = NEW.id;
            IF NEW.status = 'published' AND NEW.hidden_at IS NULL AND NEW.deadline > statement_timestamp() THEN
                INSERT INTO recruitment_index_jobs (role_id, project_id, revision)
                SELECT r.id, NEW.id, NEW.recruitment_revision FROM recruitment_roles r
                WHERE r.project_id = NEW.id
                ON CONFLICT (role_id) DO NOTHING;
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER recruitment_index_publication
            AFTER UPDATE OF status, hidden_at, recruitment_revision ON projects FOR EACH ROW
            WHEN (OLD.status IS DISTINCT FROM NEW.status OR OLD.hidden_at IS DISTINCT FROM NEW.hidden_at
                  OR OLD.recruitment_revision IS DISTINCT FROM NEW.recruitment_revision)
            EXECUTE FUNCTION refresh_recruitment_index();

        CREATE FUNCTION enqueue_new_recruitment_role() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO recruitment_index_jobs (role_id, project_id, revision)
            SELECT NEW.id, p.id, p.recruitment_revision FROM projects p
            WHERE p.id = NEW.project_id AND NEW.is_open AND p.status = 'published'
                AND p.hidden_at IS NULL AND p.deadline > statement_timestamp()
            ON CONFLICT (role_id) DO NOTHING;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER recruitment_index_new_role
            AFTER INSERT ON recruitment_roles FOR EACH ROW EXECUTE FUNCTION enqueue_new_recruitment_role();

        INSERT INTO recruitment_index_jobs (role_id, project_id, revision)
        SELECT r.id, p.id, p.recruitment_revision FROM projects p JOIN recruitment_roles r ON r.project_id = p.id
        WHERE p.status = 'published' AND p.hidden_at IS NULL AND p.deadline > statement_timestamp() AND r.is_open;
    """)


def downgrade():
    op.execute("""
        DROP TRIGGER recruitment_index_publication ON projects;
        DROP TRIGGER recruitment_index_new_role ON recruitment_roles;
        DROP FUNCTION refresh_recruitment_index();
        DROP FUNCTION enqueue_new_recruitment_role();
        DROP TABLE recruitment_index_jobs, recruitment_role_vectors;
    """)
