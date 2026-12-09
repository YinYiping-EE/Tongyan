"""Keep versioned knowledge chunks and their publication-driven index jobs."""
from alembic import op


revision = "010_knowledge_index"
down_revision = "009_task_batches"


def upgrade():
    op.execute("""
        CREATE TABLE knowledge_chunks (
            version_id bigint NOT NULL REFERENCES article_versions(id) ON DELETE CASCADE,
            position integer NOT NULL CHECK (position >= 0),
            excerpt text NOT NULL CHECK (char_length(excerpt) BETWEEN 1 AND 360),
            embedding real[] NOT NULL CHECK (cardinality(embedding) = 256),
            PRIMARY KEY (version_id, position)
        );
        CREATE TABLE knowledge_index_jobs (
            version_id bigint PRIMARY KEY REFERENCES article_versions(id) ON DELETE CASCADE,
            ready_at timestamptz NOT NULL DEFAULT now(),
            attempts integer NOT NULL DEFAULT 0,
            lease_token uuid,
            lease_until timestamptz,
            CHECK ((lease_token IS NULL) = (lease_until IS NULL))
        );
        CREATE INDEX knowledge_index_ready ON knowledge_index_jobs (ready_at, version_id);

        CREATE FUNCTION refresh_article_index() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            DELETE FROM knowledge_chunks WHERE version_id = OLD.published_version_id;
            DELETE FROM knowledge_index_jobs WHERE version_id = OLD.published_version_id;
            IF NEW.published_version_id IS NOT NULL AND NEW.hidden_at IS NULL THEN
                INSERT INTO knowledge_index_jobs (version_id) VALUES (NEW.published_version_id)
                ON CONFLICT (version_id) DO NOTHING;
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER article_index_publication
            AFTER UPDATE OF published_version_id, hidden_at ON articles FOR EACH ROW
            WHEN (OLD.published_version_id IS DISTINCT FROM NEW.published_version_id
                  OR OLD.hidden_at IS DISTINCT FROM NEW.hidden_at)
            EXECUTE FUNCTION refresh_article_index();

        INSERT INTO knowledge_index_jobs (version_id)
        SELECT a.published_version_id FROM articles a JOIN article_versions v ON v.id = a.published_version_id
        WHERE a.hidden_at IS NULL AND v.status = 'published';
    """)


def downgrade():
    op.execute("""
        DROP TRIGGER article_index_publication ON articles;
        DROP FUNCTION refresh_article_index();
        DROP TABLE knowledge_index_jobs, knowledge_chunks;
    """)
