"""Build build/lambda: the package plus its dependencies, as Linux wheels for the Lambda runtime."""

import shutil
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
out = root / "build" / "lambda"
shutil.rmtree(out, ignore_errors=True)
out.mkdir(parents=True)
subprocess.run(  # noqa: S603
    [
        sys.executable, "-m", "pip", "install", "--quiet", "--target", str(out),
        "--platform", "manylinux2014_x86_64", "--python-version", "3.12",
        "--implementation", "cp", "--only-binary=:all:", "anthropic>=2.14,<3", "pyyaml>=6.0",
    ],
    check=True,
)  # fmt: skip
shutil.copytree(
    root / "content_loop", out / "content_loop", ignore=shutil.ignore_patterns("__pycache__")
)
print(f"built {out}")
