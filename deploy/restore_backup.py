"""Restore a trusted Tongyan archive into a new, empty recovery database."""
import argparse
from hashlib import file_digest
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryFile
import time


RECOVERY_DATABASE = re.compile(r"tongyan_restore[a-z0-9_]{1,48}")
SCHEMA_VERSION = re.compile(r"[a-z0-9_]{1,32}")


def restore(archive, database, expected, expected_schema=None, *, preinstalled_vector=False):
    started = time.monotonic()
    if not RECOVERY_DATABASE.fullmatch(database):
        raise ValueError("Select a separate recovery database whose name starts with tongyan_restore.")
    if expected_schema is not None and not SCHEMA_VERSION.fullmatch(expected_schema):
        raise ValueError("Invalid expected Alembic revision.")
    vector_check = """
            IF NOT EXISTS (
                SELECT 1 FROM pg_extension WHERE extname = 'vector' AND extnamespace = 'public'::regnamespace
            ) THEN
                RAISE EXCEPTION 'Enable pgvector in the public schema of the recovery database first.';
            END IF;
    """ if preinstalled_vector else ""
    # Both interpolated values are restricted to the identifier patterns above.
    preflight = f"""
        BEGIN;
        DO $$ BEGIN
            IF current_database() <> '{database}' THEN
                RAISE EXCEPTION 'Unexpected PostgreSQL database.';
            END IF;
            IF NOT pg_try_advisory_xact_lock(625435893) THEN
                RAISE EXCEPTION 'Another recovery is using this database.';
            END IF;
            {vector_check}
            IF EXISTS (
                SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
                    AND n.nspname !~ '^pg_'
            ) THEN
                RAISE EXCEPTION 'Recovery database must be empty. Create a separate empty database.';
            END IF;
        END $$;
    """
    version_condition = f" OR revision <> '{expected_schema}'" if expected_schema is not None else ""
    postflight = f"""
        DO $$ DECLARE revision text; BEGIN
            SELECT version_num INTO STRICT revision FROM public.alembic_version;
            IF revision IS NULL OR revision !~ '^[a-z0-9_]{{1,32}}$'{version_condition} THEN
                RAISE EXCEPTION 'Unexpected backup schema revision: %', revision;
            END IF;
        END $$;
        TRUNCATE TABLE public.sessions;
        SELECT version_num FROM public.alembic_version;
        COMMIT;
    """
    with archive.open("rb") as source, TemporaryFile() as output:
        if file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError("Backup SHA-256 mismatch.")
        source.seek(0)
        command = ["psql", "--no-psqlrc", "--no-password", "--set", "ON_ERROR_STOP=1",
                   "--quiet", "--tuples-only", "--no-align", "--dbname", database, "--file", "-"]
        restore_command = ["pg_restore", "--no-owner", "--no-acl", "--file", "-"]
        if preinstalled_vector:
            # The extension and its comment are owned by the database administrator.
            restore_command.append("--no-comments")
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=output) as client:
            try:
                with client.stdin as stream:
                    stream.write(preflight.encode("ascii"))
                    stream.flush()
                    # Stream the archive SQL in the open transaction. If the producer fails,
                    # close the connection without sending COMMIT.
                    subprocess.run(restore_command, stdin=source, stdout=stream, check=True, timeout=1800)
                    stream.write(postflight.encode("ascii"))
                if client.wait(timeout=120) != 0:
                    raise subprocess.CalledProcessError(client.returncode, command)
            except BaseException:
                if client.poll() is None:
                    client.kill()
                raise
        output.seek(0)
        schema = output.read().decode("ascii").splitlines()[-1]
    return schema, time.monotonic() - started


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--database", required=True, help="An existing empty database named tongyan_restore*")
    parser.add_argument("--sha256", required=True, help="Digest obtained from the verified backup source")
    parser.add_argument("--expected-schema", help="Require this Alembic revision before committing the recovery")
    parser.add_argument("--preinstalled-vector", action="store_true",
                        help="Require pgvector in the public schema and skip restoring object comments")
    args = parser.parse_args()
    expected = args.sha256.lower()
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        parser.error("--sha256 must be a complete SHA-256 digest.")
    try:
        schema, elapsed = restore(args.archive, args.database, expected, args.expected_schema,
                                  preinstalled_vector=args.preinstalled_vector)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Recovery failed: {error}\n")
    print(f"Restored {args.database} at schema {schema} in {elapsed:.2f}s; fresh login required.")


if __name__ == "__main__":
    main()
