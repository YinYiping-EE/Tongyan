"""Create a verified PostgreSQL archive using libpq settings from the environment."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import subprocess
import tempfile


def backup(destination, keep):
    if not os.environ.get("PGDATABASE"):
        raise SystemExit("Set PGDATABASE to the Tongyan database name.")
    os.umask(0o077)
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with tempfile.TemporaryDirectory(prefix=".tongyan-", dir=destination) as staging:
        archive = Path(staging) / "database.dump"
        subprocess.run(
            ["pg_dump", "--no-password", "--format=custom", "--no-owner", "--no-acl",
             "--exclude-table-data=public.sessions",
             "--lock-wait-timeout=10000", "--file", str(archive)], check=True,
        )
        subprocess.run(["pg_restore", "--list", str(archive)], check=True, stdout=subprocess.DEVNULL)
        final = destination / f"tongyan-{stamp}.dump"
        archive.replace(final)

    pattern = re.compile(r"tongyan-\d{8}T\d{12}Z\.dump")
    archives = sorted(
        (path for path in destination.iterdir()
         if pattern.fullmatch(path.name) and not path.is_symlink() and path.is_file()),
        reverse=True,
    )
    for outdated in archives[keep:]:
        outdated.unlink(missing_ok=True)
    return final


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--keep", type=int, default=7)
    args = parser.parse_args()
    if args.keep < 1:
        parser.error("--keep must be at least 1")
    print(backup(args.destination.resolve(), args.keep))


if __name__ == "__main__":
    main()
