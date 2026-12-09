"""Validated vector batches for the shared DashScope embedding model."""
from math import hypot

from fastapi import HTTPException
from sqlalchemy import text

from .model_gateway import ModelRun, request_model


DIMENSIONS = 256
BATCH_SIZE = 10
EMBEDDING_MODEL = "text-embedding-v4"


def vector_installed(db) -> bool:
    return db.execute(text("SELECT EXISTS(SELECT 1 FROM pg_extension WHERE extname='vector')")).scalar_one()


def embed_texts(key: str, owner: int | ModelRun | None, texts: list[str]) -> list[list[float]]:
    if not 1 <= len(texts) <= BATCH_SIZE:
        return []
    try:
        response = request_model(key, owner, "embeddings", {
            "model": EMBEDDING_MODEL,
            "dimensions": DIMENSIONS,
            "encoding_format": "float",
            "input": texts,
        }, 128_000)
    except HTTPException as error:
        if owner is not None or error.status_code not in {429, 504}:
            raise
        return []
    entries = response.get("data")
    size = len(texts)
    if not isinstance(entries, list) or len(entries) != size:
        return []
    vectors = {}
    for entry in entries:
        if not isinstance(entry, dict):
            return []
        index, values = entry.get("index"), entry.get("embedding")
        if type(index) is not int or not 0 <= index < size or index in vectors:
            return []
        if not isinstance(values, list) or len(values) != DIMENSIONS:
            return []
        if any(type(value) not in (float, int) or not -1e6 <= value <= 1e6 for value in values):
            return []
        length = hypot(*values)
        if length == 0:
            return []
        vectors[index] = [value / length for value in values]
    return [vectors[i] for i in range(size)]
