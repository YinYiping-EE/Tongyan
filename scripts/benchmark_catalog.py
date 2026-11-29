"""Measure ordinary catalogue queries against a local Tongyan deployment."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import time
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

FILTERS = {
    "directory": {},
    "beginner_availability": {"direction": "ai", "beginners": "true", "max_hours": "4"},
    "keyword_category_skill": {"category": "学生科研", "skill": "Python", "q": "联调样例", "max_hours": "8"},
    "pagination": {"direction": "web", "beginners": "true", "q": "图像项目", "page": "4"},
    "summary_search": {"q": "候鸟观测手记"},
    "paused": {"status": "paused"},
    "no_results": {"q": "此词在合成目录中没有匹配项目"},
}


def project_matches(item, filters):
    if item["hidden_at"] is not None or item["recruitment_status"] != filters.get("status", "published"):
        return False
    for field in ("direction", "category"):
        if field in filters and item[field] != filters[field]:
            return False
    if "q" in filters and not any(filters["q"].casefold() in (item[field] or "").casefold()
                                  for field in ("title", "summary", "goal")):
        return False
    skills = filters.get("skill", "").casefold()
    hours = float(filters.get("max_hours", "40"))
    return bool(item["roles"]) and all(
        role["min_hours"] <= hours
        and (filters.get("beginners") != "true" or role["accepts_beginners"])
        and (not skills or skills in {value.casefold() for value in role["required_skills"]})
        and (filters.get("status") == "paused" or (role["is_open"] and role["remaining_capacity"] > 0))
        for role in item["roles"]
    )


def probe(endpoint, scenario, filters):
    start = time.perf_counter()
    try:
        with urlopen(endpoint + "?" + urlencode(filters), timeout=8) as response:
            payload = json.load(response)
        items = payload["items"]
        ids = [item["id"] for item in items]
        if (not isinstance(items, list) or not isinstance(payload["has_more"], bool) or len(items) > 20
                or (payload["has_more"] and len(items) != 20) or ids != sorted(set(ids), reverse=True)
                or bool(items) != (scenario != "no_results")
                or not all(project_matches(item, filters) for item in items)):
            ids = None
    except (OSError, URLError, ValueError, AttributeError, KeyError, TypeError):
        ids = None
    return round((time.perf_counter()-start)*1000, 2), ids


def percentile(values, fraction):
    return values[math.ceil(len(values)*fraction)-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--concurrency", type=int, default=50)
    parser.add_argument("--requests", type=int, default=500)
    args = parser.parse_args()
    if urlsplit(args.origin).hostname not in {"127.0.0.1","localhost","::1"}:
        parser.error("Run this load check against a loopback-bound validation instance.")
    if not 1 <= args.concurrency <= 100 or not args.concurrency <= args.requests <= 5000:
        parser.error("Set 1–100 workers and a request count between the worker count and 5000.")
    endpoint = args.origin.rstrip("/") + "/tongyan/api/v1/projects"
    for scenario, filters in FILTERS.items():
        if probe(endpoint, scenario, filters)[1] is None:
            parser.exit(1, f"Catalogue warm-up failed for {scenario}. Check the service and synthetic seed data.\n")
    paged = FILTERS["pagination"]
    _, first = probe(endpoint, "pagination", dict(paged, page="1"))
    _, later = probe(endpoint, "pagination", paged)
    if not first or not later or min(first) <= max(later):
        parser.exit(1, "Catalogue pagination did not advance beyond the first page.\n")
    cases = list(FILTERS)
    schedule = [cases[i % len(cases)] for i in range(args.requests)]
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        results = list(pool.map(lambda scenario: probe(endpoint, scenario, FILTERS[scenario]), schedule))
    elapsed_s = round(time.perf_counter()-started,2)
    values = sorted(elapsed for elapsed, _ in results)
    failures = sum(ids is None for _, ids in results)
    breakdown = {}
    for scenario in cases:
        samples = [(elapsed, ids) for name, (elapsed, ids) in zip(schedule, results) if name == scenario]
        if samples:
            breakdown[scenario] = {"requests": len(samples), "failures": sum(ids is None for _, ids in samples),
                                   "p95_ms": percentile(sorted(elapsed for elapsed, _ in samples), .95)}
    report = {"requests":len(results),"concurrency":args.concurrency,"failures":failures,
              "elapsed_s":elapsed_s,"p50_ms":percentile(values,.5),
              "p95_ms":percentile(values,.95),"p99_ms":percentile(values,.99),"max_ms":values[-1],
              "scenarios":breakdown}
    print(json.dumps(report))
    if failures or report["p95_ms"] > 2000:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
