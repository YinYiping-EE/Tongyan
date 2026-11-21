"""Serve a built catalog next to the local Tongyan API for integration checks."""
import argparse
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARCHIVE = ROOT / "dist/tongyan-live-catalog.zip"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--port", type=int, default=8877)
    args = parser.parse_args()
    host = "127.0.0.1"
    os.environ["APP_ORIGIN"] = f"http://{host}:{args.port}"
    sys.path.insert(0, str(ROOT / "backend"))

    from fastapi.staticfiles import StaticFiles
    import uvicorn

    from app.main import app

    with TemporaryDirectory(prefix="tongyan-live-catalog-") as staging:
        with ZipFile(args.archive) as archive:
            members = [name for name in archive.namelist() if name.startswith("site/")]
            archive.extractall(staging, members=members)
        # The API routes are registered before this static fallback.
        app.mount("/tongyan", StaticFiles(directory=Path(staging) / "site", html=True))
        uvicorn.run(app, host=host, port=args.port)


if __name__ == "__main__":
    main()
