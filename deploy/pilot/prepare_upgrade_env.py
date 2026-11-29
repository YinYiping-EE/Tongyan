"""Prepare a root-only copy of the pilot environment for the 011 database."""
import argparse
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlsplit


LIVE_ENV = Path("/etc/tongyan-pilot/api.env")
UPGRADE_DATABASE = re.compile(r"tongyan_pilot_011_[0-9]{14}")
DATABASE_SETTING = re.compile(rb"^[ \t]*DATABASE_URL[ \t]*=")


def replace_database(data, target):
    if not UPGRADE_DATABASE.fullmatch(target):
        raise ValueError("Use the timestamped 011 migration database name.")
    lines = data.splitlines(keepends=True)
    entries = [index for index, line in enumerate(lines) if DATABASE_SETTING.match(line)]
    if len(entries) != 1:
        raise ValueError("Expected exactly one DATABASE_URL assignment.")
    index, = entries
    setting, raw = lines[index].split(b"=", 1)
    value = raw.rstrip(b"\r\n")
    try:
        address = urlsplit(value.decode("ascii"))
        parameters = parse_qs(address.query, keep_blank_values=True)
    except (ValueError, UnicodeError):
        raise ValueError("The pilot database URL is invalid.") from None
    if (not value.startswith(b"postgresql+psycopg:///") or address.path != "/tongyan_pilot"
            or address.netloc or address.fragment or any(chr(byte).isspace() for byte in value)
            or parameters.get("host") != ["/var/run/postgresql"]
            or set(parameters) - {"host", "port"}):
        raise ValueError("The active database URL must point directly to the old local pilot database.")

    prefix, separator, query = value.partition(b"?")
    revised = prefix.rsplit(b"/", 1)[0] + b"/" + target.encode("ascii") + separator + query
    lines[index] = setting + b"=" + revised + raw[len(value):]
    return b"".join(lines)


def read_live_environment():
    if os.geteuid() != 0:
        raise ValueError("Run on the pilot host as root.")
    with os.fdopen(os.open(LIVE_ENV, os.O_RDONLY | os.O_NOFOLLOW), "rb") as source:
        current = os.fstat(source.fileno())
        if current.st_uid != 0 or not stat.S_ISREG(current.st_mode) or stat.S_IMODE(current.st_mode) != 0o600:
            raise ValueError("The live environment must be a root-only regular file.")
        return source.read()


def create_environment(data):
    with NamedTemporaryFile(dir=LIVE_ENV.parent, prefix=".api-011-", suffix=".env", delete=False) as output:
        path = Path(output.name)
        try:
            os.fchmod(output.fileno(), 0o600)
            os.fchown(output.fileno(), 0, 0)
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        except BaseException:
            path.unlink(missing_ok=True)
            raise
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", help="The new tongyan_pilot_011_YYYYMMDDhhmmss database")
    parser.add_argument("--check-only", action="store_true", help="Validate without saving a copy")
    args = parser.parse_args()
    try:
        data = replace_database(read_live_environment(), args.database)
        print("Migration environment validated." if args.check_only else create_environment(data))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Pilot migration environment: {error}\n")


if __name__ == "__main__":
    main()
