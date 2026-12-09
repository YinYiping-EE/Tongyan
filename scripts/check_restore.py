"""Compare a quiet validation database and its restored PostgreSQL copy (read-only)."""
import argparse
import json

import psycopg
from psycopg import sql

TABLE_KEYS = {
    "alembic_version":"version_num", "signup_codes":"digest", "users":"id",
    "profiles":"user_id", "projects":"id", "recruitment_roles":"id",
    "favorites":["user_id","project_id"], "applications":"id", "invitations":"id",
    "memberships":"id", "recruitment_events":"id", "team_tasks":"id",
    "task_dependencies":["task_id","prerequisite_id"], "task_history":"id", "team_resources":"id",
    "clubs":"id", "club_managers":["club_id","user_id"], "articles":"id",
    "article_versions":"id", "feedback":"id", "moderation_events":"id",
    "recruitment_versions":["project_id","revision"],
    "task_batches":["project_id","request_id"],
    "knowledge_chunks":["version_id","position"],
    "knowledge_index_jobs":"version_id",
    "recruitment_role_vectors":"role_id", "recruitment_index_jobs":"role_id", "ai_daily_usage":"user_id",
}
TABLE_INTRODUCTIONS = {
    "task_batches": 9, "knowledge_chunks": 10, "knowledge_index_jobs": 10,
    "recruitment_role_vectors": 11, "recruitment_index_jobs": 11, "ai_daily_usage": 12,
}


def snapshot(database):
    records = {}
    with psycopg.connect(dbname=database, connect_timeout=5) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        conn.execute("SET LOCAL TIME ZONE 'UTC'")
        revision = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        prefix = revision.split("_", 1)[0]
        migration = int(prefix) if prefix.isdecimal() else 0
        for table, columns in TABLE_KEYS.items():
            if migration < TABLE_INTRODUCTIONS.get(table, 0):
                if conn.execute("SELECT to_regclass(%s) IS NULL", (table,)).fetchone()[0]:
                    continue
            names = [columns] if isinstance(columns, str) else columns
            query = sql.SQL("""SELECT count(*),md5(coalesce(string_agg(to_jsonb(t)::text, chr(10)
                      ORDER BY {}),'')) FROM {} t""").format(
                sql.SQL(",").join(map(sql.Identifier,names)), sql.Identifier(table))
            records[table] = conn.execute(query).fetchone()
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("restored")
    args = parser.parse_args()
    if args.source == args.restored:
        parser.error("Specify two different databases.")
    source, restored = snapshot(args.source), snapshot(args.restored)
    differences = [table for table in TABLE_KEYS if source.get(table) != restored.get(table)]
    counts = {table:row[0] for table,row in restored.items()}
    print(json.dumps({"compared":len(source.keys() | restored.keys()),"differences":differences,"restored_rows":counts}))
    if differences:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
