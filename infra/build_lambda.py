"""Build the Lambda bundle in build/lambda: Linux arm64 wheels plus the geo_gate package.

Works from Windows, macOS or Linux because pip downloads manylinux wheels
instead of compiling. boto3 is already in the Lambda runtime, so it is skipped.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "lambda"
REQUIREMENTS = ["anthropic>=2.14,<3", "pyyaml>=6.0"]


def _install_command() -> list[str]:
    """Prefer uv (uv-created virtualenvs have no pip); fall back to pip."""
    uv = shutil.which("uv")
    if uv:
        return [
            uv,
            "pip",
            "install",
            "--quiet",
            "--target",
            str(OUT),
            "--python-platform",
            "aarch64-manylinux2014",
            "--python-version",
            "3.12",
            "--only-binary",
            ":all:",
            *REQUIREMENTS,
        ]
    return [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--quiet",
        "--target",
        str(OUT),
        "--platform",
        "manylinux2014_aarch64",
        "--implementation",
        "cp",
        "--python-version",
        "3.12",
        "--only-binary=:all:",
        "--upgrade",
        *REQUIREMENTS,
    ]


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    subprocess.run(_install_command(), check=True)  # noqa: S603 - fixed argv, no shell
    shutil.copytree(
        ROOT / "geo_gate", OUT / "geo_gate", ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    shutil.copytree(ROOT / "config", OUT / "config")
    for junk in OUT.glob("**/__pycache__"):
        shutil.rmtree(junk, ignore_errors=True)
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6
    print(f"Built {OUT} ({size:.1f} MB)")


if __name__ == "__main__":
    main()
