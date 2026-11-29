"""Mirror verified Tongyan PostgreSQL archives to a separate backup machine."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile


ARCHIVE = re.compile(r"tongyan-[0-9]{8}T[0-9]{12}Z\.dump")
REHEARSAL = re.compile(r"/tmp/tongyan-rehearsal\.[A-Za-z0-9]{8}/backup")
PRODUCTION_DIRECTORY = "/var/backups/tongyan-pilot"

# Executed on the backup source via SSH. Only completed archives are indexed.
REMOTE_MANIFEST = """
import hashlib
import json
from pathlib import Path
import re
import sys
directory = Path(sys.argv[1])
limit = int(sys.argv[2])
pattern = re.compile(sys.argv[3])
if directory.is_symlink() or not directory.is_dir():
    raise SystemExit("Backup directory is missing or is a symlink.")
archives = sorted((p for p in directory.iterdir()
                   if pattern.fullmatch(p.name) and p.is_file() and not p.is_symlink()), reverse=True)
result = []
for archive in archives[:limit]:
    with archive.open("rb") as source:
        size = archive.stat().st_size
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    result.append({"name": archive.name, "size": size, "sha256": digest})
print(json.dumps(result))
"""


def file_digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def ssh_command(host, parts):
    return ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4",
            host, shlex.join(parts)]


def list_archives(host, directory, keep):
    command = ssh_command(host, ["python3","-c",REMOTE_MANIFEST,directory,str(keep),ARCHIVE.pattern])
    result = subprocess.run(command,check=True,capture_output=True,text=True,timeout=180)
    entries = json.loads(result.stdout)
    if not isinstance(entries,list) or len(entries)>keep or not entries:
        raise ValueError("No completed backup archives were found, or the manifest is invalid.")
    names = set()
    for entry in entries:
        if (not isinstance(entry,dict) or not isinstance(entry.get("name"),str)
                or not ARCHIVE.fullmatch(entry["name"]) or not isinstance(entry.get("sha256"),str)
                or not re.fullmatch(r"[0-9a-f]{64}",entry["sha256"])
                or type(entry.get("size")) is not int or entry["size"] <= 0
                or entry["name"] in names):
            raise ValueError("Invalid backup manifest entry.")
        names.add(entry["name"])
    return sorted(entries,key=lambda entry:entry["name"],reverse=True)


def matches(path, entry):
    return (not path.is_symlink() and path.is_file() and path.stat().st_size == entry["size"]
            and file_digest(path) == entry["sha256"])


def mirror_archive(host, directory, destination, entry):
    name = entry["name"]
    final = destination/name
    checksum = destination/(name+".sha256")
    if final.is_symlink() or checksum.is_symlink():
        raise ValueError("A destination archive or checksum is a symlink.")
    copied = not matches(final,entry)
    with tempfile.TemporaryDirectory(prefix=".tongyan-mirror-",dir=destination) as staging:
        if copied:
            temporary = Path(staging)/name
            command = ssh_command(host,["cat","--",directory+"/"+name])
            with temporary.open("wb") as output:
                subprocess.run(command,stdout=output,check=True,timeout=1800)
                output.flush()
                os.fsync(output.fileno())
            if not matches(temporary,entry):
                raise ValueError(f"Verification failed for {name}. Existing backup files were kept.")
            temporary.replace(final)
        content = f"{entry['sha256']}  {name}\n"
        if not checksum.is_file() or checksum.read_text(encoding="ascii") != content:
            metadata = Path(staging)/checksum.name
            metadata.write_text(content,encoding="ascii")
            metadata.replace(checksum)
    return copied


def prune(destination, keep):
    archives = sorted((path for path in destination.iterdir() if not path.is_symlink() and path.is_file()
                       and ARCHIVE.fullmatch(path.name)),reverse=True)
    for path in archives[keep:]:
        path.unlink(missing_ok=True)
        checksum = destination/(path.name+".sha256")
        if checksum.is_file() and not checksum.is_symlink():
            checksum.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ssh-host",default="aliyun-ubuntu",help="An existing SSH host alias")
    parser.add_argument("--destination",type=Path,required=True)
    parser.add_argument("--keep",type=int,default=7)
    parser.add_argument("--max-age-hours",type=float,default=24.0)
    parser.add_argument("--rehearsal-directory",help="Read a temporary synthetic rehearsal backup directory")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}",args.ssh_host):
        parser.error("Specify an existing host alias, without SSH arguments.")
    if not 1 <= args.keep <= 30 or not 0 < args.max_age_hours <= 168:
        parser.error("Keep 1–30 copies; set a freshness limit greater than 0 and at most 168 hours.")
    directory = args.rehearsal_directory or PRODUCTION_DIRECTORY
    if args.rehearsal_directory and not REHEARSAL.fullmatch(directory):
        parser.error("The rehearsal directory must be a generated /tmp/tongyan-rehearsal.XXXXXXXX/backup path.")
    args.destination.mkdir(mode=0o700,parents=True,exist_ok=True)
    destination = args.destination.resolve()
    try:
        entries = list_archives(args.ssh_host,directory,args.keep)
        copied = sum(mirror_archive(args.ssh_host,directory,destination,entry) for entry in entries)
        newest = datetime.strptime(entries[0]["name"],"tongyan-%Y%m%dT%H%M%S%fZ.dump").replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc)-newest).total_seconds()/3600
        fresh = -0.1 <= age <= args.max_age_hours
        if fresh:
            prune(destination,args.keep)
    except (OSError,ValueError,subprocess.SubprocessError) as error:
        parser.exit(1,f"Backup mirror failed: {error}\n")
    print(json.dumps({"copied":copied,"already_verified":len(entries)-copied,
                      "latest":entries[0]["name"],"age_hours":round(age,3),"fresh":fresh}))
    if not fresh:
        raise SystemExit(2)


if __name__ == "__main__":
    os.umask(0o077)
    main()
