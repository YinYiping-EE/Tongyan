"""Build and query the versioned pgvector index of public knowledge excerpts."""
import argparse
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from .articles import PUBLIC_ARTICLE, PUBLIC_FIELDS, PUBLIC_SOURCE
from .db import engine, row
from .embeddings import BATCH_SIZE, embed_texts, vector_installed
from .model_gateway import model_key, redact
from .recruitment_index import build_role_index


CHUNK_SIZE = 360
CHUNK_OVERLAP = 48
MAX_DISTANCE = 0.58


def indexed_content_available(db, article_id=None) -> bool:
    if not vector_installed(db):
        return False
    if article_id is None:
        return db.execute(text("SELECT EXISTS(SELECT 1 FROM knowledge_chunks)")).scalar_one()
    return db.execute(text(f"""SELECT EXISTS (
        SELECT 1 {PUBLIC_SOURCE} JOIN knowledge_chunks k ON k.version_id=v.id
        WHERE a.id=:id AND {PUBLIC_ARTICLE}
    )"""), {"id": article_id}).scalar_one()


def public_chunks(body: str) -> list[str]:
    source = " ".join(body.split())
    if not source:
        return []
    items = []
    start = 0
    while start < len(source):
        end = min(start + CHUNK_SIZE, len(source))
        if end < len(source):
            boundary = max(source.rfind(mark, start + 240, end) for mark in "。！？.?! ")
            if boundary >= 0:
                end = boundary + 1
        items.append(source[start:end].strip())
        if end == len(source):
            break
        start = end - CHUNK_OVERLAP
    return items


def claim_job(db, token):
    job = row(db, """WITH next_job AS (
        SELECT version_id FROM knowledge_index_jobs
        WHERE ready_at <= now() AND (lease_until IS NULL OR lease_until <= now())
        ORDER BY ready_at, version_id LIMIT 1 FOR UPDATE SKIP LOCKED
    )
    UPDATE knowledge_index_jobs j SET lease_token=:token, lease_until=now()+interval '3 minutes'
    FROM next_job WHERE j.version_id=next_job.version_id RETURNING j.version_id""", token=token)
    if not job:
        db.rollback()
        return None, None
    article = row(db, f"""SELECT v.title, v.body {PUBLIC_SOURCE}
        WHERE v.id=:id AND {PUBLIC_ARTICLE}""", id=job.version_id)
    db.commit()
    return job.version_id, article


def finish_job(db, version_id, token, chunks, vectors):
    public = row(db, f"""SELECT a.id {PUBLIC_SOURCE}
        WHERE v.id=:id AND {PUBLIC_ARTICLE} FOR SHARE OF a""", id=version_id)
    params = {"id": version_id, "token": token}
    # Match the publication trigger's order: article first, then its queued job.
    owned = row(db, """SELECT version_id FROM knowledge_index_jobs
        WHERE version_id=:id AND lease_token=:token FOR UPDATE""", **params)
    if not owned:
        db.rollback()
        return False
    if public and chunks and not vectors:
        db.execute(text("""UPDATE knowledge_index_jobs SET attempts=attempts+1,
            ready_at=now()+make_interval(mins=>LEAST(attempts+1, 15)),
            lease_token=NULL,lease_until=NULL WHERE version_id=:id AND lease_token=:token"""), params)
        db.commit()
        return False
    if public and chunks:
        db.execute(text("""INSERT INTO knowledge_chunks(version_id,position,excerpt,embedding)
            VALUES (:id,:position,:excerpt,CAST(:embedding AS real[]))
            ON CONFLICT (version_id,position) DO UPDATE SET excerpt=excluded.excerpt,embedding=excluded.embedding"""), [
            dict(id=version_id, position=i, excerpt=excerpt, embedding=vector)
            for i, (excerpt, vector) in enumerate(zip(chunks, vectors, strict=True))
        ])
    db.execute(text("DELETE FROM knowledge_index_jobs WHERE version_id=:id AND lease_token=:token"), params)
    db.commit()
    return bool(public and vectors)


def build_index(db, key, limit):
    indexed = 0
    for _ in range(limit):
        token = uuid4()
        version_id, article = claim_job(db, token)
        if version_id is None:
            break
        # Redact before taking overlapping slices so contact strings cannot leak across a boundary.
        chunks = public_chunks(redact(article.body)) if article else []
        vectors = []
        if chunks:
            title = redact(article.title)
            for offset in range(0, len(chunks), BATCH_SIZE):
                batch = [f"{title}\n{excerpt}" for excerpt in chunks[offset:offset + BATCH_SIZE]]
                result = embed_texts(key, None, batch)
                if not result:
                    vectors = []
                    break
                vectors.extend(result)
        indexed += finish_job(db, version_id, token, chunks, vectors)
    return indexed


def semantic_excerpts(db, vector, article_id=None):
    return [dict(item) for item in db.execute(text(f"""WITH best AS (
        SELECT DISTINCT ON (a.id) {PUBLIC_FIELDS}, k.excerpt,
            CAST(k.embedding AS vector(256)) <=> CAST(CAST(:vector AS real[]) AS vector(256)) AS distance
        {PUBLIC_SOURCE} JOIN knowledge_chunks k ON k.version_id=v.id
        WHERE {PUBLIC_ARTICLE} AND (CAST(:article_id AS bigint) IS NULL OR a.id=:article_id)
        ORDER BY a.id, distance, k.position
    )
    SELECT * FROM best WHERE distance <= :max_distance ORDER BY distance,id LIMIT 3"""),
        {"vector": vector, "max_distance": MAX_DISTANCE, "article_id": article_id}).mappings()]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=4, choices=range(1, 21))
    parser.add_argument("--recruitment-batches", type=int, default=0, choices=range(0, 11))
    args = parser.parse_args(argv)
    key = model_key()
    if not key:
        parser.exit(2, "Indexing requires DASHSCOPE_API_KEY.\n")
    with Session(engine) as db:
        if not vector_installed(db):
            parser.exit(2, "Indexing requires the pgvector extension.\n")
        if args.recruitment_batches:
            print(f"Indexed recruitment roles: {build_role_index(db, key, args.recruitment_batches)}")
        print(f"Indexed article versions: {build_index(db, key, args.limit)}")


if __name__ == "__main__":
    main()
