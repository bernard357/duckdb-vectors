"""GitHub reads each workflow: a file that is not valid YAML runs no check."""

from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).parents[1] / ".github" / "workflows"


@pytest.mark.parametrize("path", sorted(WORKFLOWS.glob("*.yml")), ids=lambda p: p.name)
def test_a_workflow_is_valid_and_each_step_does_something(path):
    jobs = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]
    assert jobs
    for job in jobs.values():
        for step in job.get("steps", []):
            assert "uses" in step or isinstance(step["run"], str)
