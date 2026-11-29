"""Store clubs, published article revisions and moderation records."""
from alembic import op

revision = "004_content_moderation"
down_revision = "003_team_workspace"


def upgrade():
    op.execute("""
        ALTER TABLE users ADD COLUMN is_admin boolean NOT NULL DEFAULT false;
        CREATE TABLE moderation_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            actor_id bigint NOT NULL REFERENCES users,
            object_type text NOT NULL,
            object_id bigint NOT NULL,
            action text NOT NULL,
            result text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE clubs (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            name text NOT NULL CHECK (char_length(name) BETWEEN 2 AND 50),
            description text NOT NULL,
            direction text NOT NULL,
            activities jsonb NOT NULL DEFAULT '[]',
            active boolean NOT NULL DEFAULT true,
            updated_by bigint NOT NULL REFERENCES users,
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
        );
        CREATE TABLE club_managers (
            club_id bigint REFERENCES clubs,
            user_id bigint REFERENCES users,
            PRIMARY KEY(club_id, user_id)
        );
        ALTER TABLE projects ADD COLUMN club_id bigint REFERENCES clubs;
        CREATE INDEX projects_by_club ON projects(club_id, id);

        CREATE TABLE articles (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            author_id bigint NOT NULL REFERENCES users,
            published_version_id bigint,
            hidden_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE article_versions (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            article_id bigint NOT NULL REFERENCES articles,
            revision integer NOT NULL CHECK (revision > 0),
            title text NOT NULL,
            direction text NOT NULL,
            stage text NOT NULL,
            body text NOT NULL,
            source text NOT NULL,
            source_url text,
            "authorization" text NOT NULL,
            status text NOT NULL DEFAULT 'draft' CHECK (status IN (
                'draft','in_review','published','returned','superseded')),
            review_note text,
            reviewer_id bigint REFERENCES users,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE (article_id, revision),
            UNIQUE (article_id, id)
        );
        ALTER TABLE articles ADD FOREIGN KEY (id, published_version_id)
            REFERENCES article_versions(article_id, id);
        CREATE UNIQUE INDEX single_pending_article_review ON article_versions(article_id)
            WHERE status='in_review';
        CREATE INDEX author_articles ON articles(author_id,id);

        CREATE TABLE feedback (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            author_id bigint NOT NULL REFERENCES users,
            project_id bigint REFERENCES projects,
            article_id bigint REFERENCES articles,
            resource_id bigint REFERENCES team_resources,
            category text NOT NULL,
            description text NOT NULL,
            status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved')),
            resolution_action text CHECK (resolution_action IN ('close','request_changes','hide')),
            resolution text,
            handled_by bigint REFERENCES users,
            handled_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            CHECK (num_nonnulls(project_id, article_id, resource_id) = 1)
        );
        CREATE INDEX feedback_by_author ON feedback(author_id,id);
    """)


def downgrade():
    op.execute("""
        DROP TABLE feedback;
        ALTER TABLE articles DROP CONSTRAINT articles_id_published_version_id_fkey;
        DROP TABLE article_versions, articles;
        ALTER TABLE projects DROP COLUMN club_id;
        DROP TABLE club_managers, clubs, moderation_events;
        ALTER TABLE users DROP COLUMN is_admin;
    """)
