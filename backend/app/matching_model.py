"""Convert verified criteria and public recruitment terms into embedding inputs."""
from collections.abc import Sequence
from unicodedata import normalize

from .embeddings import BATCH_SIZE, embed_texts
from .model_gateway import REDACTION, redact


MAX_CANDIDATES = BATCH_SIZE - 1
SEMANTIC_VERSION = "embedding-35-rules-65-v1"
INDEX_VERSION = "pgvector-35-rules-65-v1"


def match_query(skills: list[str], directions: list[str], interests: Sequence[str] = (), description: str = "") -> str:
    def safe_tags(tags):
        return ", ".join(tag for tag in tags if REDACTION not in redact(tag))[:300]

    topic = redact(normalize("NFKC", description)).replace(REDACTION, " ").strip()
    fields = [("想参与的工作 / Desired work", topic),
              ("技能 / Skills", safe_tags(skills)), ("方向 / Interests", safe_tags(directions)),
              ("想做的工作 / Work interests", safe_tags(interests))]
    return "\n".join(f"{label}: {value}" for label, value in fields if value)


def role_text(item: dict) -> str:
    return "\n".join(redact(value)[:300] for value in (
        item["title"], item["direction"], item["summary"] or "", item["goal"], item["role_name"],
        ", ".join(item["required_skills"]),
        item["prerequisites"], item["responsibilities"],
    ))


def semantic_scores(key: str, user_id: int, query: str, candidates: list[dict]) -> dict[int, float]:
    if not query or not candidates:
        return {}
    vectors = embed_texts(key, user_id, [query, *(role_text(item) for item in candidates)])
    if not vectors:
        return {}

    return {
        item["role_id"]: max(0., min(1., sum(a * b for a, b in zip(vectors[0], vectors[index]))))
        for index, item in enumerate(candidates, 1)
    }
