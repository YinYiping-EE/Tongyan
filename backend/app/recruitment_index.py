"""Build the current public role index in leased, bounded batches."""
from uuid import uuid4

from sqlalchemy import text

from .embeddings import BATCH_SIZE, embed_texts, vector_installed
from .matching_model import role_text


CURRENT_ROLE = """p.recruitment_revision=j.revision AND p.status='published'
    AND p.hidden_at IS NULL AND p.deadline>statement_timestamp() AND r.is_open"""
JOB_SOURCE = """FROM recruitment_index_jobs j JOIN projects p ON p.id=j.project_id
    JOIN recruitment_roles r ON r.id=j.role_id AND r.project_id=p.id"""


def role_index_available(db):
    return vector_installed(db) and db.execute(text("""SELECT EXISTS (
        SELECT 1 FROM recruitment_role_vectors e JOIN projects p ON p.id=e.project_id
        WHERE p.recruitment_revision=e.revision AND p.status='published'
            AND p.hidden_at IS NULL AND p.deadline>statement_timestamp()
    )""")).scalar_one()


def claim_batch(db, token):
    jobs = db.execute(text("""WITH queued AS (
        SELECT role_id FROM recruitment_index_jobs
        WHERE ready_at<=now() AND (lease_until IS NULL OR lease_until<=now())
        ORDER BY ready_at, role_id LIMIT :size FOR UPDATE SKIP LOCKED
    )
    UPDATE recruitment_index_jobs j SET lease_token=:token,lease_until=now()+interval '3 minutes'
    FROM queued WHERE queued.role_id=j.role_id RETURNING j.project_id"""),
        {"token": token, "size": BATCH_SIZE}).scalars().all()
    roles = db.execute(text(f"""SELECT r.id AS role_id,r.name AS role_name,r.required_skills,
        r.prerequisites,r.responsibilities,p.title,p.summary,p.goal,p.direction
        {JOB_SOURCE} WHERE j.lease_token=:token AND {CURRENT_ROLE} ORDER BY r.id"""),
        {"token": token}).mappings().all() if jobs else []
    db.commit()
    return sorted(set(jobs)), roles


def finish_batch(db, token, projects, vectors):
    # Take project locks before queue locks, as recruitment mutations do.
    db.execute(text("""SELECT id FROM projects WHERE id=ANY(:projects)
        ORDER BY id FOR SHARE"""), {"projects": projects}).all()
    current = db.execute(text(f"""SELECT j.role_id,j.project_id,j.revision
        {JOB_SOURCE} WHERE j.lease_token=:token AND {CURRENT_ROLE}
        ORDER BY j.role_id FOR UPDATE OF j"""), {"token": token}).mappings().all()
    completed = [dict(job, embedding=vectors[job["role_id"]])
                 for job in current if job["role_id"] in vectors]
    if completed:
        db.execute(text("""INSERT INTO recruitment_role_vectors(role_id,project_id,revision,embedding)
            VALUES (:role_id,:project_id,:revision,CAST(:embedding AS real[]))
            ON CONFLICT (role_id) DO UPDATE SET revision=excluded.revision,embedding=excluded.embedding"""), completed)
    retry = [job["role_id"] for job in current if job["role_id"] not in vectors]
    db.execute(text("""DELETE FROM recruitment_index_jobs WHERE lease_token=:token
        AND NOT role_id=ANY(CAST(:retry AS bigint[]))"""), {"token": token, "retry": retry})
    if retry:
        db.execute(text("""UPDATE recruitment_index_jobs SET attempts=attempts+1,
            ready_at=now()+make_interval(mins=>LEAST(attempts+1, 15)),lease_token=NULL,lease_until=NULL
            WHERE lease_token=:token AND role_id=ANY(:retry)"""), {"token": token, "retry": retry})
    db.commit()
    return len(completed)


def build_role_index(db, key, batches):
    indexed = 0
    for _ in range(batches):
        token = uuid4()
        projects, roles = claim_batch(db, token)
        if not projects:
            break
        embeddings = embed_texts(key, None, [role_text(role) for role in roles]) if roles else []
        vectors = {role["role_id"]: vector for role, vector in zip(roles, embeddings)}
        indexed += finish_batch(db, token, projects, vectors)
    return indexed
