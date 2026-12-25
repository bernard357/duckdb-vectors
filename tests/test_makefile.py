"""The Makefile stops at the first command that fails, on every version of make."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(shutil.which("make") is None, reason="needs make")


def test_a_recipe_stops_at_the_first_failure(tmp_path):
    # .ONESHELL runs a recipe in one shell, whose status is the last command's:
    # a lint error was hidden by the check that followed it.
    extra = tmp_path / "extra.mk"
    extra.write_text("fails-first:\n\t@false\n\t@echo reached\n", encoding="utf-8")
    result = subprocess.run(
        ["make", "--no-print-directory", "-f", "Makefile", "-f", str(extra)]
        + ["fails-first"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "reached" not in result.stdout
