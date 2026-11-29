"""Package the browser module, TypeScript declarations, sources, and integration guide."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/"integration/tongyan-client"
BUILD = ROOT/"dist/tongyan-client"


def main():
    subprocess.run(["node",str(ROOT/"frontend/node_modules/typescript/bin/tsc"),
                    "-p",str(SOURCE/"tsconfig.json")],check=True)
    entries = {name:(BUILD/name).read_bytes() for name in ("client.js","types.js","client.d.ts","types.d.ts")}
    entries["README.md"] = (SOURCE/"README.md").read_bytes()
    for name in ("client.ts","types.ts"):
        entries["source/"+name] = (SOURCE/name).read_bytes()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    archive = ROOT/"dist"/f"tongyan-client-{stamp}.zip"
    manifest = {name:sha256(data).hexdigest() for name,data in entries.items()}
    with ZipFile(archive,"w",ZIP_DEFLATED) as output:
        for name,data in entries.items():
            output.writestr(name,data)
        output.writestr("manifest.json",json.dumps(manifest,indent=2)+"\n")
    print(archive)


if __name__ == "__main__":
    main()
