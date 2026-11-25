"""Semantic scoring for a bounded batch of eligible public roles."""
from math import hypot, isfinite

from .model_gateway import REDACTION, redact, request_model


DIMENSIONS = 256
MAX_CANDIDATES = 9
SEMANTIC_VERSION = "embedding-35-rules-65-v1"


def match_query(skills: list[str], directions: list[str]) -> str:
    def safe_tags(tags):
        return ", ".join(tag for tag in tags if REDACTION not in redact(tag))[:300]

    fields = [("技能 / Skills", safe_tags(skills)), ("方向 / Interests", safe_tags(directions))]
    return "\n".join(f"{label}: {value}" for label, value in fields if value)


def role_text(item: dict) -> str:
    return "\n".join(redact(value)[:300] for value in (
        item["title"], item["direction"], item["summary"] or "", item["goal"], item["role_name"],
        ", ".join(item["matched_skills"] + item["missing_skills"]),
        item["prerequisites"], item["responsibilities"],
    ))


def semantic_scores(key: str, user_id: int, query: str, candidates: list[dict]) -> dict[int, float]:
    if not query or not candidates:
        return {}
    response = request_model(key, user_id, "embeddings", {
        "model": "text-embedding-v4",
        "dimensions": DIMENSIONS,
        "encoding_format": "float",
        "input": [query, *(role_text(item) for item in candidates)],
    }, 128_000)

    entries = response.get("data")
    size = len(candidates) + 1
    if not isinstance(entries, list) or len(entries) != size:
        return {}
    vectors = {}
    for entry in entries:
        if not isinstance(entry, dict):
            return {}
        index, values = entry.get("index"), entry.get("embedding")
        if type(index) is not int or not 0 <= index < size or index in vectors:
            return {}
        if not isinstance(values, list) or len(values) != DIMENSIONS:
            return {}
        # The provider should return small finite floats. Reject invalid responses as a whole.
        if any(type(value) not in (float, int) or not -1e6 <= value <= 1e6 for value in values):
            return {}
        length = hypot(*values)
        if length == 0 or not isfinite(length):
            return {}
        vectors[index] = [value / length for value in values]

    return {
        item["role_id"]: max(0., min(1., sum(a * b for a, b in zip(vectors[0], vectors[index]))))
        for index, item in enumerate(candidates, 1)
    }
