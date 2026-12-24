"""Deterministic project matching and team skills coverage."""
from collections import Counter
import json
import re
from unicodedata import normalize

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from .accounts import identity
from .guest_search import charge_guest
from .coverage_model import explain_groups, skill_set
from .db import db_session, row
from .embeddings import embed_texts, vector_installed
from .matching_intent import IntentInput, interpret
from .matching_model import INDEX_VERSION, MAX_CANDIDATES, SEMANTIC_VERSION, match_query, semantic_scores
from .matching_preferences import ranked_topics
from .model_gateway import model_key
from .projects import Form, Short
from .recruitment import ROLES_WITH_REMAINING, RecruitmentError
from .team_access import team_access

router = APIRouter()
RANKING_VERSION = "tags-70-30-v1"
POINTS_VERSION = "recommendation-points-v1"
LOW_RECOMMENDATION_SCORE = .55
RESULT_LIMIT = 3
COVERAGE_VERSION = "coverage-constraints-v2"
GROUP_SEARCH_LIMIT = 2000


class MatchInput(Form):
    skills: list[Short] | None = Field(default=None,max_length=50)
    directions: list[Short] | None = Field(default=None,max_length=20)
    weekly_hours: float | None = Field(default=None,ge=.5,le=40)
    beginners: bool = False
    limit_directions: bool = False
    flexible: bool = False
    limit_hours: bool = False
    description: str = Field(default="", max_length=500)


class MatchPreviewInput(MatchInput):
    skills: list[Short] = Field(default_factory=list, max_length=50)
    directions: list[Short] = Field(default_factory=list, max_length=20)


class SemanticMatchInput(MatchInput):
    interests: list[Short] = Field(default_factory=list, max_length=4)


def match_criteria(db: Session, data: MatchInput, user_id: int):
    profile = row(db,"SELECT skills,interest,weekly_hours FROM profiles WHERE user_id=:id",id=user_id)
    skills = data.skills if data.skills is not None else (profile.skills if profile else [])
    directions = data.directions if data.directions is not None else ([profile.interest] if profile else [])
    hours = data.weekly_hours if data.weekly_hours is not None else (profile.weekly_hours if profile else None)
    if data.flexible and "weekly_hours" in data.model_fields_set and data.weekly_hours is None:
        hours = None
    if hours is None and not data.flexible:
        raise RecruitmentError(422,"AVAILABILITY_REQUIRED","请填写每周可投入时间")
    return dict(skills=skills, directions=directions, hours=hours, beginners=data.beginners,
                limit_directions=data.limit_directions, flexible=data.flexible,
                limit_hours=data.limit_hours, user_id=user_id, preferences=ranked_topics(data.description))


TRAINING_LABEL = r"[(（]\s*(入组培训|入组后培训|training provided)\s*[)）]$"
SKILL_ALIASES = {"c语言": "c", "c language": "c", "js": "javascript", "nodejs": "node.js"}


def skill_key(tag):
    name = normalize("NFKC", tag).strip().lower()
    name = re.sub(r"(?<=[a-z0-9+#])(?:基础|入门)$", "", name).strip()
    return SKILL_ALIASES.get(name, name)


@router.get("/recommendations/skills")
def open_skill_tags(db: Session = Depends(db_session)):
    """Only labels already visible on active roles with remaining places."""
    return db.execute(text(f"""
        SELECT DISTINCT trim(label) AS tag
        FROM projects p JOIN {ROLES_WITH_REMAINING} r ON r.project_id=p.id
        CROSS JOIN LATERAL unnest(r.required_skills) AS label
        WHERE p.status='published' AND p.hidden_at IS NULL AND p.deadline>statement_timestamp()
            AND r.is_open AND r.remaining_capacity>0 AND trim(label)<>''
        ORDER BY tag
    """)).scalars().all()


def matching_labels(skills, labels):
    known = set()
    for tag in skills:
        known.add(skill_key(tag))
        if not re.search(r"或|\sor\s", tag, re.I):
            known.update(skill_key(part) for part in tag.split("/") if part.strip())
    matched = skill_set(skills)
    for label in labels:
        if re.search(TRAINING_LABEL, label, re.I):
            continue
        for alternative in re.split(r"或者?|\s+or\s+", label, flags=re.I):
            parts = [skill_key(part) for part in alternative.split("/") if part.strip()]
            if parts and known.issuperset(parts):
                matched.add(label.strip().lower())
                break
    return sorted(matched)


@router.post("/recommendations/rules")
def recommend(data: MatchInput, user=Depends(identity), db: Session = Depends(db_session)):
    criteria = match_criteria(db, data, user["id"])
    items = rank_roles(db, **criteria)
    result = match_result(db, items, criteria["hours"])
    if items and model_key() and match_query(criteria["skills"], criteria["directions"]):
        result["model_available"] = True
    return result


@router.post("/recommendations/semantic")
def recommend_semantic(data: SemanticMatchInput, user=Depends(identity), db: Session = Depends(db_session)):
    criteria = match_criteria(db, data, user["id"])
    key = model_key()
    query = match_query(criteria["skills"], criteria["directions"], data.interests, data.description)
    if not key or not query:
        return match_result(db, rank_roles(db, **criteria), criteria["hours"])

    items = rank_roles(db, **criteria, limit=MAX_CANDIDATES, inspect_index=vector_installed(db))
    if not items:
        return match_result(db, [], criteria["hours"])
    indexed = items[0].get("has_indexed_candidates", False)
    db.rollback()
    if indexed:
        vectors = embed_texts(key, user["id"], [query])
        if vectors:
            ranked = rank_roles(db, **criteria, query_vector=vectors[0])
            if any(item["semantic_similarity"] is not None for item in ranked):
                return match_result(db, ranked, criteria["hours"], INDEX_VERSION)
        return match_result(db, rank_roles(db, **criteria), criteria["hours"])

    scores = semantic_scores(key, user["id"], query, items)
    current = rank_roles(db, **criteria, limit=MAX_CANDIDATES)
    if not scores:
        return match_result(db, current, criteria["hours"])

    versions = {item["role_id"]: item["recruitment_revision"] for item in items}
    scored = []
    unscored = []
    rule_weight = rule_score_weight(data.flexible, criteria["hours"])
    for item in current:
        role_id = item["role_id"]
        if role_id in scores and versions[role_id] == item["recruitment_revision"]:
            similarity = scores[role_id]
            scored.append(dict(item, semantic_similarity=similarity,
                               semantic_score=float(item["score"]) * rule_weight + similarity * (1 - rule_weight)))
        elif data.flexible:
            unscored.append(item)
    if not scored:
        return match_result(db, current, criteria["hours"])
    ranked = sorted(scored + unscored, key=lambda item: (
        item.get("preference_rank") or 0, item.get("semantic_score", float(item["score"]) * rule_weight), item["score"],
    ), reverse=True)
    return match_result(db, ranked, criteria["hours"], SEMANTIC_VERSION)


@router.post("/recommendations/interpret")
def interpret_intent(data: IntentInput, user=Depends(identity), db: Session = Depends(db_session)):
    key = model_key()
    if not key:
        raise RecruitmentError(503, "MATCH_MODEL_DISABLED", "AI 条件提取暂不可用，可直接填写条件")
    db.rollback()
    result = interpret(key, user["id"], data.description)
    if result is None:
        raise RecruitmentError(502, "MATCH_MODEL_UNAVAILABLE", "暂时无法提取条件，可直接填写")
    return result


@router.post("/recommendations/preview")
def preview(data: MatchPreviewInput, request: Request, response: Response, db: Session = Depends(db_session)):
    if data.weekly_hours is None and not data.flexible:
        raise RecruitmentError(422, "AVAILABILITY_REQUIRED", "请填写每周可投入时间")
    charge_guest(request, response, db)
    items = rank_roles(db, data.skills, data.directions, data.weekly_hours, data.beginners,
                       data.limit_directions, flexible=data.flexible, limit_hours=data.limit_hours,
                       preferences=ranked_topics(data.description))
    return match_result(db, items, data.weekly_hours)


def rule_score_weight(flexible, hours):
    if not flexible:
        return .65
    return 2 / 3 if hours is None else .75


def rank_roles(db, skills, directions, hours, beginners, limit_directions, *, user_id=None, limit=RESULT_LIMIT,
               query_vector=None, inspect_index=False, flexible=False, limit_hours=False, preferences=()):
    vector_join = ""
    similarity = ""
    score = ""
    select_model = ""
    order = "score DESC"
    rule_weight = rule_score_weight(flexible, hours)
    vector_weight = 1 - rule_weight
    if inspect_index or query_vector is not None:
        vector_join = """LEFT JOIN recruitment_role_vectors e ON e.role_id=r.id
            AND e.project_id=p.id AND e.revision=p.recruitment_revision"""
    if inspect_index:
        similarity = ", bool_or(e.role_id IS NOT NULL) OVER () AS has_indexed_candidates"
        select_model = ", has_indexed_candidates"
    if query_vector is not None:
        similarity = """, CASE WHEN e.role_id IS NOT NULL THEN
            greatest(0.0, least(1.0, 1.0 - (CAST(e.embedding AS vector(256))
                <=> CAST(CAST(:query_vector AS real[]) AS vector(256))))) END AS semantic_similarity"""
        score = """, CASE WHEN semantic_similarity IS NOT NULL
            THEN score*:rule_weight+semantic_similarity*:vector_weight END AS semantic_score"""
        select_model = ", semantic_similarity, semantic_score"
        order = "coalesce(semantic_score, score*:rule_weight) DESC, score DESC"

    preference_join = ""
    preference_fields = ""
    if preferences:
        order = f"preference_rank DESC NULLS LAST, {order}"
        preference_fields = ", preference.tier AS preference_rank, preference.label AS matched_preference"
        preference_join = """LEFT JOIN LATERAL (
            SELECT tier, label FROM jsonb_to_recordset(CAST(:preferences AS jsonb))
                AS terms(tier integer, label text, pattern text)
            WHERE concat_ws(' ', p.direction, p.title, p.goal, p.summary, r.name, r.responsibilities,
                            array_to_string(r.required_skills, ' ')) ~* pattern
            ORDER BY tier DESC, label ASC LIMIT 1
        ) preference ON true"""

    # Resolve alternatives before SQL ranking, retaining the original label for display.
    known_labels = matching_labels(skills, open_skill_tags(db)) if skills else []
    matches = db.execute(text(f"""
        WITH candidates AS (
            SELECT p.id AS project_id,p.title,p.direction,p.deadline,p.recruitment_revision,p.goal,p.summary,
                v.created_at AS terms_updated_at,r.id AS role_id,r.name AS role_name,
                r.min_hours,r.accepts_beginners,r.remaining_capacity,r.prerequisites,r.responsibilities,r.required_skills,
                tags.matched_skills,tags.missing_skills,tags.coverage,
                ARRAY(SELECT trim(tag) FROM unnest(r.required_skills) AS tag
                      WHERE trim(tag) ~* :training) AS training_skills,
                CASE WHEN lower(trim(p.direction))=ANY(CAST(:directions AS text[]))
                THEN CASE WHEN :flexible THEN 1.0 ELSE 1.0/nullif(cardinality(CAST(:directions AS text[])),0) END
                ELSE 0::numeric END AS direction_overlap
                {similarity} {preference_fields}
            FROM projects p JOIN {ROLES_WITH_REMAINING} r ON r.project_id=p.id
            LEFT JOIN recruitment_versions v ON v.project_id=p.id AND v.revision=p.recruitment_revision
            {vector_join}
            {preference_join}
            CROSS JOIN LATERAL (
                SELECT coalesce(array_agg(display ORDER BY normalized) FILTER (WHERE known),'{{}}') AS matched_skills,
                    coalesce(array_agg(display ORDER BY normalized) FILTER (WHERE NOT known),'{{}}') AS missing_skills,
                    coalesce(count(*) FILTER (WHERE known)::numeric / nullif(count(*),0),1) AS coverage
                FROM (
                    SELECT lower(trim(s.value)) AS normalized,
                        (array_agg(trim(s.value) ORDER BY s.ordinality))[1] AS display,
                        lower(trim(s.value))=ANY(CAST(:skills AS text[])) AS known
                    FROM unnest(r.required_skills) WITH ORDINALITY AS s(value,ordinality)
                    WHERE trim(s.value)<>'' AND trim(s.value) !~* :training GROUP BY lower(trim(s.value))
                ) requirements
            ) tags
            WHERE p.status='published' AND p.hidden_at IS NULL AND p.deadline>statement_timestamp()
                AND r.is_open AND r.remaining_capacity>0
                AND (CAST(:hours AS numeric) IS NULL OR (:flexible AND NOT :limit_hours) OR r.min_hours<=:hours)
                AND (NOT :beginners OR r.accepts_beginners) AND p.owner_id IS DISTINCT FROM :user
                AND (NOT :limit_directions OR cardinality(CAST(:directions AS text[]))=0
                     OR lower(trim(p.direction))=ANY(CAST(:directions AS text[])))
                AND NOT EXISTS (SELECT 1 FROM memberships m WHERE m.project_id=p.id AND m.user_id=:user
                                AND m.left_at IS NULL)
                AND NOT EXISTS (
                    SELECT 1 FROM applications a LEFT JOIN invitations i ON i.application_id=a.id
                    WHERE a.project_id=p.id AND a.applicant_id=:user AND
                        (a.status='pending_review' OR
                         (a.status='awaiting_confirmation' AND i.expires_at>statement_timestamp()))
                )
        ), points AS (
            SELECT *,
                CASE WHEN cardinality(CAST(:skills AS text[]))=0
                      OR cardinality(matched_skills)+cardinality(missing_skills)=0 THEN 15
                     ELSE coverage*30 END AS skill_points,
                CASE WHEN cardinality(CAST(:directions AS text[]))=0 THEN 10
                     ELSE direction_overlap*20 END AS direction_points,
                CASE WHEN CAST(:hours AS numeric) IS NULL THEN NULL
                     WHEN min_hours<=:hours THEN 25
                     ELSE -least(25, (min_hours-:hours)*5) END AS time_points
            FROM candidates
        ), scores AS (
            SELECT *,CASE WHEN :flexible THEN greatest(0,(skill_points+direction_points+coalesce(time_points,0))
                                  / CASE WHEN time_points IS NULL THEN 50.0 ELSE 75.0 END)
                          ELSE coverage*0.7+direction_overlap*0.3 END AS score FROM points
        ), ranked AS (
            SELECT *,row_number() OVER (PARTITION BY project_id ORDER BY {order},role_id) AS place
            FROM (SELECT * {score} FROM scores) scored
        )
        SELECT project_id,title,direction,deadline,recruitment_revision,terms_updated_at,role_id,role_name,goal,summary,
            min_hours,accepts_beginners,remaining_capacity,prerequisites,responsibilities,required_skills,matched_skills,
            missing_skills,training_skills,coverage,direction_overlap,score,
            CASE WHEN :flexible THEN skill_points END AS skill_points,
            CASE WHEN :flexible THEN direction_points END AS direction_points,
            CASE WHEN :flexible THEN time_points END AS time_points {select_model}
            {", preference_rank, matched_preference" if preferences else ""} FROM ranked WHERE place=1
        ORDER BY {order},terms_updated_at DESC NULLS LAST,project_id ASC LIMIT :limit
    """), dict(directions=sorted(skill_set(directions)),skills=known_labels,training=TRAINING_LABEL,hours=hours,
               beginners=beginners,limit_directions=limit_directions,user=user_id,limit=limit,
               query_vector=query_vector,flexible=flexible,limit_hours=limit_hours,
               rule_weight=rule_weight,vector_weight=vector_weight,
               **({"preferences": json.dumps(preferences)} if preferences else {}))).mappings()
    return [dict(match) for match in matches]


def match_result(db, items, hours, method=RANKING_VERSION):
    items = items[:RESULT_LIMIT]
    by_direction = preparation_articles(db,{item["direction"] for item in items}) if items else {}
    points = bool(items and items[0].get("skill_points") is not None)
    semantic = method in {INDEX_VERSION, SEMANTIC_VERSION}
    if points:
        method = POINTS_VERSION + ("-semantic" if semantic else "")
    result = {"method":method,"weekly_hours":hours,"items":[
        dict({key: value for key, value in item.items() if key not in {"goal", "summary", "required_skills"}
              and (value is not None or key not in {"semantic_similarity", "semantic_score",
                                                    "skill_points", "direction_points", "time_points",
                                                    "preference_rank", "matched_preference"})},
             preparation_articles=by_direction.get(item["direction"], []))
        for item in items
    ]}
    if points:
        for item in result["items"]:
            item["ranking_score"] = item.get("semantic_score", float(item["score"]) * (rule_score_weight(True, hours) if semantic else 1))
        result["low_confidence"] = all(item["ranking_score"] < LOW_RECOMMENDATION_SCORE for item in result["items"])
    return result


def preparation_articles(db, directions):
    articles = db.execute(text("""SELECT * FROM (
        SELECT a.id,v.title,v.direction,v.stage,v.revision,v.source,v.source_url,v.updated_at,
            row_number() OVER (PARTITION BY v.direction ORDER BY v.updated_at DESC,a.id ASC) AS position
        FROM articles a JOIN article_versions v ON v.id=a.published_version_id
        WHERE a.hidden_at IS NULL AND v.status='published' AND v.direction=ANY(:directions)
    ) ranked WHERE position<=2 ORDER BY direction,position"""),{"directions":sorted(directions)}).mappings()
    result = {}
    for article in articles:
        result.setdefault(article.direction,[]).append({k:v for k,v in article.items() if k!="position"})
    return result


def greedy_groups(relevant, needed, free_slots):
    groups = {}
    for start in relevant[:8]:
        selected = [start]
        unseen = needed - start["skill_set"]
        occupied = Counter({start["role_id"]:1})
        users = {start["user_id"]}
        while unseen:
            eligible = (candidate for candidate in relevant
                        if candidate["user_id"] not in users
                        and occupied[candidate["role_id"]] < free_slots[candidate["role_id"]]
                        and candidate["skill_set"] & unseen)
            next_pick = min(eligible,key=lambda c:(-len(c["skill_set"] & unseen),c["application_id"]),default=None)
            if next_pick is None:
                break
            selected.append(next_pick)
            occupied[next_pick["role_id"]] += 1
            users.add(next_pick["user_id"])
            unseen -= next_pick["skill_set"]
        key = tuple(sorted(candidate["application_id"] for candidate in selected))
        groups[key] = (selected,unseen)
    return groups


def group_extensions(selected, unseen, users, occupied, options):
    for candidate in options:
        role = candidate["role_id"]
        yield (selected + (candidate,), unseen - candidate["skill_set"],
               users | {candidate["user_id"]}, {**occupied, role: occupied.get(role, 0) + 1})


def find_complete_groups(relevant, needed, free_slots, groups):
    """Branch on applicants who can cover a missing skill under the current constraints."""
    by_skill = {skill: [] for skill in needed}
    for candidate in relevant:
        for skill in candidate["skill_set"] & needed:
            by_skill[skill].append(candidate)
    if not all(by_skill.values()):
        return False

    ordered_skills = sorted(needed, key=lambda skill: (len(by_skill[skill]), skill))
    feasible_count = sum(not unseen for _, unseen in groups.values())
    frontier = [iter([((), needed, frozenset(), {})])]
    visited = set()
    for _ in range(GROUP_SEARCH_LIMIT):
        while frontier:
            state = next(frontier[-1], None)
            if state is not None:
                break
            frontier.pop()
        if not frontier:
            return False

        selected, unseen, users, occupied = state
        key = tuple(sorted(candidate["application_id"] for candidate in selected))
        if key in visited:
            continue
        visited.add(key)
        if not unseen:
            if key not in groups:
                groups[key] = (selected, unseen)
                feasible_count += 1
            if feasible_count >= 3:
                return False
            continue

        skill = next(skill for skill in ordered_skills if skill in unseen)
        options = [c for c in by_skill[skill] if c["user_id"] not in users
                   and occupied.get(c["role_id"], 0) < free_slots[c["role_id"]]]
        options.sort(key=lambda c: (-len(c["skill_set"] & unseen), c["application_id"]))
        frontier.append(group_extensions(selected, unseen, users, occupied, options))
    return True


def build_groups(candidates, needed, free_slots):
    if not needed:
        return [], False
    relevant = [c for c in candidates if c["skill_set"] & needed and free_slots.get(c["role_id"], 0) > 0]
    relevant.sort(key=lambda c: (-len(c["skill_set"] & needed), c["application_id"]))
    groups = greedy_groups(relevant, needed, free_slots)
    search_limited = sum(not unseen for _, unseen in groups.values()) < 3 and find_complete_groups(
        relevant, needed, free_slots, groups)

    ordered = sorted(groups.items(),key=lambda entry:(len(entry[1][1]),len(entry[0]),entry[0]))
    return ([{"candidates":[{k:v for k,v in candidate.items() if k!="skill_set"} for candidate in selected],
              "covered_skills":sorted(needed - unseen),"missing_skills":sorted(unseen),
              "feasible":not unseen} for _,(selected,unseen) in ordered[:3]], search_limited)


@router.get("/projects/{project_id}/coverage")
def team_coverage(project_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    return coverage_snapshot(db, project_id, user["id"])


@router.post("/projects/{project_id}/coverage/explanation")
def explain_coverage(project_id: int, user=Depends(identity), db: Session = Depends(db_session)):
    current = coverage_snapshot(db, project_id, user["id"])
    key = model_key()
    if not key or not current["groups"]:
        return {"coverage": current, "explanations": [], "changed": False}
    explanations = explain_groups(key, user["id"], current)
    refreshed = coverage_snapshot(db, project_id, user["id"])
    changed = refreshed != current
    return {"coverage": refreshed, "explanations": [] if changed else explanations, "changed": changed}


def coverage_snapshot(db, project_id, user_id):
    project, _ = team_access(db,project_id,user_id,owner=True)
    roles = db.execute(text(f"""SELECT id,name,is_open,min_hours,required_skills,remaining_capacity
        FROM {ROLES_WITH_REMAINING} r WHERE project_id=:p ORDER BY id"""),{"p":project_id}).mappings().all()
    members = db.execute(text("""SELECT m.id,m.role_id,m.user_id,coalesce(p.display_name,u.username) AS display_name,
        coalesce(p.skills,ARRAY(SELECT jsonb_array_elements_text(a.profile_snapshot->'skills'))) AS skills
        FROM memberships m JOIN users u ON u.id=m.user_id LEFT JOIN profiles p ON p.user_id=m.user_id
        LEFT JOIN applications a ON a.id=m.application_id
        WHERE m.project_id=:p AND m.left_at IS NULL ORDER BY m.id"""),{"p":project_id}).mappings().all()

    key_skills = set().union(*(skill_set(role.required_skills) for role in roles))
    team_skills = set().union(*(skill_set(member.skills) for member in members))
    needed = key_skills - team_skills
    free_slots = {role.id:role.remaining_capacity for role in roles if role.is_open and role.remaining_capacity>0}
    candidates = []
    if needed and free_slots and project.status=="published" and not project.hidden_at:
        records = db.execute(text("""SELECT a.id AS application_id,a.applicant_id AS user_id,a.role_id,a.weekly_hours,
            a.profile_snapshot->>'display_name' AS display_name,
            ARRAY(SELECT jsonb_array_elements_text(a.profile_snapshot->'skills')) AS skills,
            a.status AS application_status
            FROM applications a JOIN projects p ON p.id=a.project_id JOIN recruitment_roles r ON r.id=a.role_id
            LEFT JOIN invitations i ON i.application_id=a.id
            WHERE a.project_id=:p AND p.deadline>statement_timestamp()
            AND a.role_id=ANY(:roles) AND a.weekly_hours>=r.min_hours
            AND (a.status='pending_review' OR
                (a.status='awaiting_confirmation' AND i.expires_at>statement_timestamp()))
            AND NOT EXISTS (SELECT 1 FROM memberships m WHERE m.project_id=a.project_id
                            AND m.user_id=a.applicant_id AND m.left_at IS NULL)
            ORDER BY a.id"""),dict(p=project_id,roles=list(free_slots))).mappings()
        candidates = [dict(candidate,skill_set=skill_set(candidate.skills)) for candidate in records]

    # The project lock protects the snapshot, and the search only uses the copied data.
    db.rollback()
    groups, search_limited = build_groups(candidates, needed, free_slots)
    return {"method":COVERAGE_VERSION,"project_id":project_id,"recruitment_revision":project.recruitment_revision,
            "required_skills":sorted(key_skills),"covered_skills":sorted(key_skills & team_skills),
            "missing_skills":sorted(needed),"members":[dict(member) for member in members],
            "roles":[dict(role) for role in roles],"groups":groups,"search_limited":search_limited,
            "model_available":bool(groups and model_key()),
            "candidates_without_skills":sum(not candidate["skill_set"] for candidate in candidates)}
