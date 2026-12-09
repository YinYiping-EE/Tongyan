"""Refresh the public competition calendar snapshot using the source's read-only listing."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from http.cookiejar import CookieJar
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import UUID

SOURCE = "https://4m8k535c3cxr1.doubaoapps.com/app/app_17fvng89tsf"
OUTPUT = Path(__file__).resolve().parents[1] / "integration/live-catalog/competitions-data.json"
TYPES = ("other", "skill", "culture", "innovation", "academic", "career")
GROUPS = ("all", "vocational", "undergraduate")
FIELDS = (
    "id", "name", "organizer", "targetGroup", "competitionType", "registrationStart",
    "registrationEnd", "competitionStart", "competitionEnd", "registrationMethod",
    "officialUrl", "sourceName", "sourceUrl", "status", "description", "level", "track",
    "levelDisplay", "trackDisplay", "dept", "isKey", "createdAt", "updatedAt",
)
REQUEST_TIMEOUT = 20


class CompetitionSource:
    def __init__(self):
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))
        with self.opener.open(SOURCE, timeout=REQUEST_TIMEOUT) as response:
            match = re.search(r'window\.csrfToken\s*=\s*"([A-Za-z0-9_-]+)"', response.read().decode("utf-8"))
        if not match:
            raise ValueError("The public app did not initialize an anonymous session")
        self.headers = {
            "Accept": "application/json",
            "Referer": SOURCE,
            "X-Page-Route": "/",
            "X-Suda-Csrf-Token": match.group(1),
        }

    def listing(self, page=1, page_size=100, **filters):
        query = urlencode(dict(page=page, pageSize=page_size, **filters))
        request = Request(f"{SOURCE}/api/competitions?{query}", headers=self.headers)
        with self.opener.open(request, timeout=REQUEST_TIMEOUT) as response:
            result = json.load(response)
        if not isinstance(result, dict):
            raise ValueError("Unexpected competitions listing")
        total = result.get("total")
        if (type(total) is not int or total < 0 or result.get("page") != page
                or result.get("pageSize") != page_size or not isinstance(result.get("items"), list)):
            raise ValueError("Invalid pagination metadata in the competitions listing")
        expected_count = min(page_size, max(0, total - (page - 1) * page_size))
        if len(result["items"]) != expected_count:
            raise ValueError("The source returned an incomplete competitions page")
        return result


def partition(source, competition_type, group=None):
    filters = {"competitionType": competition_type}
    if group:
        filters["targetGroup"] = group
    page = source.listing(**filters)
    total = page["total"]
    records = {}
    for number in range(1, (total + 99) // 100 + 1):
        if number > 1:
            page = source.listing(page=number, **filters)
        if page["total"] != total:
            raise ValueError(f"The source total changed during collection for {filters}")
        for item in page["items"]:
            if not isinstance(item, dict) or not all(field in item for field in FIELDS):
                raise ValueError("The source returned a competition with missing fields")
            if (item["competitionType"] != competition_type or (group and item["targetGroup"] != group)
                    or not isinstance(item["name"], str) or not item["name"].strip()
                    or not isinstance(item["id"], str)):
                raise ValueError(f"The source returned an invalid competition for {filters}")
            UUID(item["id"])
            records[item["id"]] = {field: item[field] for field in FIELDS}
    return total, records


def collect(source):
    expected = source.listing(page_size=1)["total"]
    if not expected:
        raise ValueError("The source returned an empty catalogue")
    records = {}
    for competition_type in TYPES:
        total, entries = partition(source, competition_type)
        # The source can repeat equal-ranked records across pages. Split only
        # those types further and check each disjoint competition group.
        if len(entries) != total:
            entries = {}
            for group in GROUPS:
                group_total, group_entries = partition(source, competition_type, group)
                if len(group_entries) != group_total or entries.keys() & group_entries.keys():
                    raise ValueError(f"Duplicate IDs while collecting {competition_type}/{group}")
                entries.update(group_entries)
        if len(entries) != total or records.keys() & entries.keys():
            raise ValueError(f"Could not collect every unique record for {competition_type}")
        records.update(entries)
    if len(records) != expected or source.listing(page_size=1)["total"] != expected:
        raise ValueError(f"Collected {len(records)} unique records. Expected {expected}")
    return sorted(records.values(), key=lambda item: item["id"])


def write_snapshot(path, records):
    snapshot = {"sourceUrl": SOURCE, "retrievedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "items": records}
    temp_path = None
    try:
        with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", newline="\n", delete=False) as temp:
            temp_path = Path(temp.name)
            json.dump(snapshot, temp, ensure_ascii=False, indent=2)
            temp.write("\n")
        temp_path.replace(path)
    finally:
        if temp_path:
            temp_path.unlink(missing_ok=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT, help="Path for the validated JSON snapshot")
    args = parser.parse_args()
    try:
        records = collect(CompetitionSource())
        write_snapshot(args.output, records)
    except (OSError, URLError, ValueError) as error:
        parser.exit(1, f"Competition import failed: {error}\n")
    print(f"Saved {len(records)} public competitions to {args.output}")


if __name__ == "__main__":
    main()
