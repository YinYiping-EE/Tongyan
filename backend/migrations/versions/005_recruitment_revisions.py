"""Keep recruitment revisions and the terms under which invitations were sent."""
from alembic import op

revision = "005_recruitment_revisions"
down_revision = "004_content_moderation"


def upgrade():
    op.execute("""
        ALTER TABLE projects ADD COLUMN recruitment_revision integer NOT NULL DEFAULT 1
            CHECK (recruitment_revision > 0);
        ALTER TABLE recruitment_roles ADD COLUMN is_open boolean NOT NULL DEFAULT true;
        ALTER TABLE invitations ADD COLUMN recruitment_revision integer NOT NULL DEFAULT 1
            CHECK (recruitment_revision > 0);
        ALTER TABLE applications ADD COLUMN recruitment_revision integer NOT NULL DEFAULT 1
            CHECK (recruitment_revision > 0);
        ALTER TABLE memberships ADD COLUMN accepted_recruitment_revision integer;
        UPDATE memberships SET accepted_recruitment_revision=1 WHERE invitation_id IS NOT NULL;
        ALTER TABLE profiles ADD COLUMN preferred_roles text[] NOT NULL DEFAULT '{}';

        CREATE TABLE recruitment_versions (
            project_id bigint REFERENCES projects,
            revision integer NOT NULL CHECK (revision > 0),
            actor_id bigint NOT NULL REFERENCES users,
            terms jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY(project_id, revision)
        );
        INSERT INTO recruitment_versions(project_id,revision,actor_id,terms)
        SELECT p.id,p.recruitment_revision,p.owner_id,
            (to_jsonb(p) - ARRAY['hidden_at','status']) || jsonb_build_object(
              'roles',coalesce((SELECT jsonb_agg(to_jsonb(r) ORDER BY r.id)
                                FROM recruitment_roles r WHERE r.project_id=p.id),'[]'))
        FROM projects p WHERE p.status<>'draft';
    """)


def downgrade():
    op.execute("""
        DROP TABLE recruitment_versions;
        ALTER TABLE profiles DROP COLUMN preferred_roles;
        ALTER TABLE memberships DROP COLUMN accepted_recruitment_revision;
        ALTER TABLE applications DROP COLUMN recruitment_revision;
        ALTER TABLE invitations DROP COLUMN recruitment_revision;
        ALTER TABLE recruitment_roles DROP COLUMN is_open;
        ALTER TABLE projects DROP COLUMN recruitment_revision;
    """)
