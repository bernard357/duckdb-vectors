"""Run the code blocks of the quickstart tutorial and fail if one breaks.

The page ``documentation/quickstart-tutorial.md`` is the first thing a newcomer
runs, so it must never break silently. This script extracts its ``shell`` and
``python`` blocks, runs them in order in one temporary directory, and exits
non-zero on the first failure.

Skipped on purpose: the install blocks (``pip install``, ``uv add``), which
would change the environment, and the blocks that clone the repository, which
need the network. Run the script with the environment that has
``duckdb-vectors`` installed, as ``make check-quickstart`` does.
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_PAGE = Path("documentation/quickstart-tutorial.md")
FENCE = re.compile(r"^```(\w+)[^\n]*\n(.*?)^```", re.DOTALL | re.MULTILINE)
SKIPPED = ("pip install", "uv add", "git clone")


def extract_blocks(text: str) -> list[tuple[str, str]]:
    """Return the ``(language, code)`` of every runnable block, in page order.

    Lines of a shell block that start with ``$ `` are commands. Heredoc bodies
    are kept as they are, so a block stays runnable once the prompts are cut.
    """
    blocks = []
    for language, body in FENCE.findall(text):
        if language not in ("shell", "python"):
            continue
        if any(marker in body for marker in SKIPPED):
            continue
        if language == "shell":
            body = "\n".join(
                line[2:] if line.startswith("$ ") else line
                for line in body.splitlines()
            )
        blocks.append((language, body))
    return blocks


def run_blocks(blocks: list[tuple[str, str]], workdir: Path) -> int:
    """Run the blocks in ``workdir`` and return the first failing exit code."""
    env = dict(os.environ)
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env["PATH"]
    for number, (language, code) in enumerate(blocks, start=1):
        command = (
            ["sh", "-e", "-c", code]
            if language == "shell"
            else [
                sys.executable,
                "-c",
                code,
            ]
        )
        print(f"block {number} ({language})", flush=True)
        result = subprocess.run(command, cwd=workdir, env=env, check=False)
        if result.returncode != 0:
            print(f"block {number} failed with exit code {result.returncode}")
            print(code)
            return result.returncode
    return 0


def main() -> int:
    """Parse the command line, then run the blocks of the page."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("page", nargs="?", type=Path, default=DEFAULT_PAGE)
    args = parser.parse_args()
    blocks = extract_blocks(args.page.read_text(encoding="utf-8"))
    if not blocks:
        print(f"no runnable block found in {args.page}")
        return 1
    with tempfile.TemporaryDirectory() as directory:
        return run_blocks(blocks, Path(directory))


if __name__ == "__main__":
    sys.exit(main())
