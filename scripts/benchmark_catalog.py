"""Measure ordinary catalogue queries against a local Tongyan deployment."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import time
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

FILTERS = [
    {},
    {"direction":"ai","beginners":"true","max_hours":"4"},
    {"category":"学生科研","skill":"Python","q":"联调样例","max_hours":"8"},
    {"direction":"web","beginners":"true","q":"图像项目","page":"4"},
]


def probe(url):
    start = time.perf_counter()
    try:
        with urlopen(url, timeout=8) as response:
            payload = json.load(response)
        valid = isinstance(payload.get("items"), list) and bool(payload["items"])
    except (OSError, URLError, ValueError, AttributeError):
        valid = False
    return round((time.perf_counter()-start)*1000, 2), valid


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
    queries = [endpoint + "?" + urlencode(filters) for filters in FILTERS]
    if not all(probe(url)[1] for url in queries):
        parser.exit(1, "Catalogue warm-up failed. Check the service and synthetic seed data.\n")
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        results = list(pool.map(probe, (queries[i%len(queries)] for i in range(args.requests))))
    values = sorted(elapsed for elapsed, _ in results)
    failures = sum(not valid for _, valid in results)
    report = {"requests":len(results),"concurrency":args.concurrency,"failures":failures,
              "elapsed_s":round(time.perf_counter()-started,2),"p50_ms":percentile(values,.5),
              "p95_ms":percentile(values,.95),"p99_ms":percentile(values,.99),"max_ms":values[-1]}
    print(json.dumps(report))
    if failures or report["p95_ms"] > 2000:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
