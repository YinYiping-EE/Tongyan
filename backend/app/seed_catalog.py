"""Populate a dedicated rehearsal database with a synthetic recruitment catalogue."""
import argparse
import secrets

from sqlalchemy import text

from .accounts import hasher
from .db import engine


def seed(db_name, count):
    with engine.begin() as conn:
        actual = conn.execute(text("SELECT current_database()")).scalar_one()
        if actual != db_name or not actual.startswith("tongyan_validation"):
            raise SystemExit("Use a dedicated database named tongyan_validation* matching --database.")
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('tongyan_validation_catalog'))"))
        # This fixture owner has a random unusable password and publishes only test data.
        owner_id = conn.execute(text("""INSERT INTO users(username,password_hash)
            VALUES ('validation_catalog_owner',:password_hash)
            ON CONFLICT(username) DO NOTHING RETURNING id"""),
            {"password_hash":hasher.hash(secrets.token_urlsafe(32))}).scalar_one_or_none()
        if owner_id is None:
            raise SystemExit("Catalogue already exists. For a different size use an empty validation database.")
        conn.execute(text("""WITH made AS (
            INSERT INTO projects(owner_id,title,category,direction,goal,expected_output,starts_at,ends_at,deadline,status,summary)
            SELECT :owner_id,'联调样例图像项目 '||i,
                CASE WHEN i % 2=0 THEN '学生科研' ELSE '学科竞赛' END,
                CASE WHEN i % 3=0 THEN 'web' ELSE 'ai' END,
                '核对校园样本并整理图像分类记录','分类标注表与核对说明',
                now()+interval '2 days',now()+interval '35 days',
                now()+CASE WHEN i % 10=5 THEN interval '-1 day' ELSE interval '1 day' END,
                CASE WHEN i % 10=0 THEN 'paused' ELSE 'published' END,
                CASE WHEN i % 11=0 THEN '整理候鸟观测手记并对照图像记录' END
            FROM generate_series(1,:count) AS g(i) RETURNING id
        ), owners AS (
            INSERT INTO memberships(project_id,user_id) SELECT id,:owner_id FROM made
        ) INSERT INTO recruitment_roles(project_id,name,capacity,min_hours,accepts_beginners,
                prerequisites,responsibilities,required_skills)
            SELECT id, r.name, 2, r.hours, r.beginner, r.prerequisite,'整理样本并复核结果',ARRAY['Python']
            FROM made CROSS JOIN (VALUES ('样本整理',4,true,'会读列表与循环'),
                ('模型训练',8,false,'有分类模型训练经验')) AS r(name,hours,beginner,prerequisite)"""),
            {"owner_id":owner_id,"count":count})
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("ANALYZE projects"))
        conn.execute(text("ANALYZE recruitment_roles"))
        conn.execute(text("ANALYZE memberships"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--projects", type=int, default=1000)
    args = parser.parse_args()
    if not 1 <= args.projects <= 10000:
        parser.error("--projects must be in 1–10000")
    seed(args.database, args.projects)
    print(f"Created {args.projects} synthetic projects with two roles each.")


if __name__ == "__main__":
    main()
