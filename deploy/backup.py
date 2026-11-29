"""Create a verified PostgreSQL archive using libpq settings from the environment."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import subprocess
import tempfile


def api_connection(directory):
    from psycopg import ProgrammingError
    from psycopg.conninfo import conninfo_to_dict

    url = os.environ.get("DATABASE_URL", "")
    prefix = "postgresql+psycopg://"
    if not url.startswith(prefix):
        raise ValueError("Set DATABASE_URL to the pilot API's postgresql+psycopg URL.")
    try:
        options = conninfo_to_dict("postgresql://" + url[len(prefix):])
    except ProgrammingError:
        raise ValueError("DATABASE_URL is not a valid PostgreSQL connection URL.") from None
    if not options.get("dbname") or "service" in options:
        raise ValueError("DATABASE_URL must specify the database directly.")
    if any(value != value.strip() or "\n" in value or "\r" in value for value in options.values()):
        raise ValueError("DATABASE_URL contains a value that cannot be written to a libpq service file.")

    service = directory / "pg_service.conf"
    service.write_text("[tongyan-backup]\n" + "".join(f"{key}={value}\n" for key, value in options.items()),
                       encoding="utf-8")
    environment = dict(os.environ, PGSERVICEFILE=str(service))
    del environment["DATABASE_URL"]
    return ["--dbname", "service=tongyan-backup"], environment


def backup(destination, keep, *, use_database_url=False):
    if not use_database_url and not os.environ.get("PGDATABASE"):
        raise SystemExit("Set PGDATABASE to the Tongyan database name.")
    os.umask(0o077)
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with tempfile.TemporaryDirectory(prefix=".tongyan-", dir=destination) as staging:
        directory = Path(staging)
        archive = directory / "database.dump"
        connection, environment = api_connection(directory) if use_database_url else ([], None)
        subprocess.run(
            ["pg_dump", "--no-password", "--format=custom", "--no-owner", "--no-acl",
             "--exclude-table-data=public.sessions",
             "--lock-wait-timeout=10000", "--file", str(archive), *connection], env=environment, check=True,
        )
        subprocess.run(["pg_restore", "--list", str(archive)], env=environment, check=True, stdout=subprocess.DEVNULL)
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
    parser.add_argument("--use-database-url", action="store_true", help="Back up the database configured for the pilot API")
    args = parser.parse_args()
    if args.keep < 1:
        parser.error("--keep must be at least 1")
    try:
        print(backup(args.destination.resolve(), args.keep, use_database_url=args.use_database_url))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Backup failed: {error}\n")


if __name__ == "__main__":
    main()
