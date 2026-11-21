"""Restore a trusted Tongyan archive into a new, empty recovery database."""
import argparse
from hashlib import file_digest
from pathlib import Path
import re
import subprocess
import sys
import time


def query(database, sql):
    result = subprocess.run(
        ["psql", "--no-psqlrc", "--no-password", "--set", "ON_ERROR_STOP=1",
         "--quiet", "--tuples-only", "--no-align", "--dbname", database, "--command", sql],
        check=True, capture_output=True, text=True, timeout=30,
    )
    return result.stdout.strip()


def restore(archive, database, expected):
    started = time.monotonic()
    archive = archive.resolve()
    with archive.open("rb") as source:
        if file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError("Backup SHA-256 mismatch.")
    if query(database, "SELECT current_database()") != database:
        raise ValueError("Unexpected PostgreSQL database.")
    relations = query(database, """
        SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
            AND n.nspname !~ '^pg_';
    """)
    if relations != "0":
        raise ValueError("Recovery database must be empty. Create a separate empty database.")

    subprocess.run(
        ["pg_restore", "--list", str(archive)],
        check=True, stdout=subprocess.DEVNULL, timeout=120,
    )
    subprocess.run(
        ["pg_restore", "--no-password", "--single-transaction", "--exit-on-error",
         "--no-owner", "--no-acl", "--dbname", database, str(archive)],
        check=True, timeout=1800,
    )
    # Older archives may contain sessions. Require a fresh login after recovery.
    query(database, "TRUNCATE TABLE public.sessions;")
    schema = query(database, "SELECT version_num FROM public.alembic_version;")
    return schema, time.monotonic() - started


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--database", required=True, help="An existing empty database named tongyan_restore*")
    parser.add_argument("--sha256", required=True, help="Digest obtained from the verified backup source")
    args = parser.parse_args()
    if not re.fullmatch(r"tongyan_restore[a-z0-9_]{1,48}", args.database):
        parser.error("Select a separate recovery database whose name starts with tongyan_restore.")
    expected = args.sha256.lower()
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        parser.error("--sha256 must be a complete SHA-256 digest.")
    try:
        schema, elapsed = restore(args.archive, args.database, expected)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            print(error.stderr.strip(), file=sys.stderr)
        parser.exit(1, f"Recovery failed: {error}\n")
    print(f"Restored {args.database} at schema {schema} in {elapsed:.2f}s; fresh login required.")


if __name__ == "__main__":
    main()
