"""Prepare a study-local copy of the pinned SDK and its test dependencies."""

from pathlib import Path, PurePosixPath
import os
import subprocess
import sys
from tempfile import TemporaryFile
from zipfile import ZipFile

PIN = "d7845c073a2b9ba5ab2817ecf93d3e45ef24cd14"
ORIGIN = "https://github.com/modelcontextprotocol/python-sdk"
ROOT = Path(__file__).resolve().parent


def setup(upstream):
    def git(*args, **options):
        return subprocess.run(
            ["git", "-C", str(upstream), *args], check=True, **options
        )

    head = git("rev-parse", "HEAD", capture_output=True).stdout.decode().strip()
    origin = git(
        "remote", "get-url", "origin", capture_output=True
    ).stdout.decode().strip()
    if head != PIN or origin.removesuffix(".git") != ORIGIN:
        raise SystemExit("Expected the official SDK checkout at the exact study pin.")

    archive_root = ROOT / ".sdk"
    dependencies = ROOT / ".deps"
    if archive_root.exists() or dependencies.exists():
        raise SystemExit("Use a clean study checkout for dependency preparation.")

    archive_root.mkdir()
    with TemporaryFile() as archive:
        git("archive", "--format=zip", PIN, "--", "src", "README.md", "LICENSE", "pyproject.toml", stdout=archive)
        archive.seek(0)
        with ZipFile(archive) as zipped:
            for name in zipped.namelist():
                path = PurePosixPath(name)
                if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
                    raise RuntimeError("Unexpected path in SDK archive.")
            zipped.extractall(archive_root)

    env = dict(os.environ, UV_DYNAMIC_VERSIONING_BYPASS="2.3.1.dev17")
    subprocess.run(
        [
            sys.executable, "-m", "pip", "--isolated", "install",
            "--index-url", "https://pypi.org/simple", "--disable-pip-version-check",
            "--no-compile", "--target", str(dependencies),
            str(archive_root), str(archive_root / "src/mcp-types"), "pytest==9.2.0",
        ],
        env=env,
        check=True,
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python prepare_study.py SDK_CHECKOUT")
    setup(Path(sys.argv[1]).resolve(strict=True))
