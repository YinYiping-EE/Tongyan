"""Check DashScope chat and embeddings once using synthetic data."""
import argparse
import json
from time import monotonic

from fastapi import HTTPException

from .embeddings import DIMENSIONS, EMBEDDING_MODEL, embed_texts
from .model_gateway import CHAT_MODEL, ModelRun, model_key, structured_chat


SAMPLE = "校园项目招募连通性检测"


def measure(operation):
    started = monotonic()
    try:
        status = "passed" if operation() else "invalid_response"
    except HTTPException as error:
        status = f"http_{error.status_code}"
    return {"status": status, "elapsed_ms": round((monotonic() - started) * 1000)}


def main(argv=None):
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    key = model_key()
    if not key:
        print(json.dumps({"configured": False}))
        return 2

    run = ModelRun()
    try:
        run.start(None)
        chat = measure(lambda: structured_chat(
            key, run,
            '这是接口连通性测试。请仅返回 JSON 对象 {"ok": true}，无需解释。',
            {"test": SAMPLE}, max_tokens=32,
        ).get("ok") is True)
        embedding = measure(lambda: bool(embed_texts(key, run, [SAMPLE])))
    finally:
        run.close()
    print(json.dumps({
        "configured": True,
        "chat": {"model": CHAT_MODEL, **chat},
        "embedding": {"model": EMBEDDING_MODEL, "dimensions": DIMENSIONS, **embedding},
    }))
    return 0 if chat["status"] == embedding["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
