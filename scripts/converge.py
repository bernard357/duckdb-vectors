"""Assess a feature's code, documentation and spec for drift.

The converge loop compares three artifacts: the spec is the intent, the
feature files and the CLI are the executable truth, and ``documentation/``
is the durable prose. This prototype runs the two mechanical detectors:

- coverage: ``FR-xxx`` requirements of the spec against the ``@FR-xxx`` tags
  of the feature files, scoped by the ``# Source:`` line of each file;
- generated surfaces: the manifest schema, ``llms.txt`` and the CLI reference
  against what the code produces.

It writes ``convergence.md`` beside the spec. Findings are stable ids, and a
line ``- <ID> -- <reason>`` under ``## Accepted`` keeps a finding accepted on
the next run. Exit 0 when nothing is open, 1 when a finding is open, 2 on a
missing input.

Run it with ``python -m scripts.converge``, or ``make converge``.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FEATURES = ROOT / "features"
DEFAULT_DOCUMENTATION = ROOT / "documentation"
FEATURE_FILE = ROOT / ".specify" / "feature.json"
REPORT_NAME = "convergence.md"

TAG = re.compile(r"@([\w.-]+)")
SCENARIO = re.compile(r"^\s*Scenario(?: Outline)?:\s*(.+?)\s*$")
FEATURE = re.compile(r"^\s*Feature:")
SOURCE = re.compile(r"^#\s*Source:\s*(.+?)\s*$")
REQUIREMENT = re.compile(r"\b(FR-\d{3})\b")
SUCCESS = re.compile(r"\b(SC-\d{3})\b")
HEADING = re.compile(r"^###\s+(\S+)\s*$", re.MULTILINE)
COUNT_CLAIM = re.compile(r"(\d+) commands")
ACCEPTED_HEADING = re.compile(r"^##\s+Accepted\s*$", re.MULTILINE)
ACCEPTED_LINE = re.compile(r"^-\s+([A-Z][\w-]+)\s*(?:--\s*)?(.*)$")


class Scenario(BaseModel):
    """One Gherkin scenario, with the file and source it comes from."""

    feature: str
    name: str
    source: str | None = None
    tags: list[str] = Field(default_factory=list)


class Finding(BaseModel):
    """One drift between an obligation and its evidence.

    ``authority`` names the artifact that is right, and ``target`` the one
    to change, so the loop never emits two opposing tasks for one drift.
    """

    id: str
    gap_type: str
    severity: str
    authority: str
    source_ref: str
    evidence: str
    target: str
    status: str = "open"


class CommandResult(BaseModel):
    """The exit code and streams of one external check."""

    code: int
    stdout: str = ""
    stderr: str = ""


class Assessment(BaseModel):
    """Everything one converge run measured, ready to render."""

    feature: str
    spec: str
    requirements: int
    criteria: int
    scenarios: int
    scoped: int
    findings: list[Finding] = Field(default_factory=list)
    accepted: dict[str, str] = Field(default_factory=dict)


def unique(values: list[str]) -> list[str]:
    """Return the values in order, without duplicates."""
    return list(dict.fromkeys(values))


def spec_ids(spec: Path) -> tuple[list[str], list[str]]:
    """Return the FR and SC identifiers a spec defines, in order."""
    text = spec.read_text(encoding="utf-8")
    return unique(REQUIREMENT.findall(text)), unique(SUCCESS.findall(text))


def parse_feature(path: Path, root: Path) -> list[Scenario]:
    """Return the scenarios of one feature file.

    A tag before ``Feature:`` covers every scenario of the file; a tag line
    before a scenario covers that scenario. The ``# Source:`` comment names
    the spec or issue the file was drafted from.
    """
    relative = path.relative_to(root).as_posix()
    source: str | None = None
    pending: list[str] = []
    inherited: list[str] = []
    scenarios: list[Scenario] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if match := SOURCE.match(line):
            source = match.group(1)
        elif line.lstrip().startswith("@"):
            pending.extend(TAG.findall(line))
        elif FEATURE.match(line):
            inherited, pending = pending, []
        elif match := SCENARIO.match(line):
            scenarios.append(
                Scenario(
                    feature=relative,
                    name=match.group(1),
                    source=source,
                    tags=[*inherited, *pending],
                )
            )
            pending = []
    return scenarios


def parse_features(root: Path) -> list[Scenario]:
    """Return the scenarios of every feature file under ``root``."""
    scenarios: list[Scenario] = []
    for path in sorted(root.glob("*.feature")):
        scenarios.extend(parse_feature(path, root))
    return scenarios


def scope_keys(spec: Path) -> set[str]:
    """Return the tokens that name a spec in a ``# Source:`` line."""
    folder = spec.parent.name
    keys = {folder}
    prefix = folder.split("-", 1)[0]
    if prefix.isdigit():
        keys.add(prefix)
    return keys


def is_scoped(source: str | None, keys: set[str]) -> bool:
    """Say whether a source line names one of the spec's ``keys``."""
    if not source:
        return False
    tokens = {token.lstrip("#") for token in re.findall(r"[\w#-]+", source)}
    return bool(keys & tokens)


def coverage_findings(
    requirements: list[str], scenarios: list[Scenario], spec: Path
) -> list[Finding]:
    """Compare the spec's FR ids with the tags of the feature files."""
    keys = scope_keys(spec)
    scoped = [scenario for scenario in scenarios if is_scoped(scenario.source, keys)]
    scoped_tags = {tag for s in scoped for tag in s.tags if tag.startswith("FR-")}
    shared_tags = {
        tag
        for s in scenarios
        if not is_scoped(s.source, keys)
        for tag in s.tags
        if tag.startswith("FR-")
    }
    findings: list[Finding] = []
    for requirement in requirements:
        if requirement in scoped_tags:
            continue
        if requirement in shared_tags:
            findings.append(
                Finding(
                    id=f"COV-SHARED-{requirement}",
                    gap_type="partial",
                    severity="LOW",
                    authority="spec",
                    source_ref=requirement,
                    evidence=(
                        "tagged only by feature files whose Source does not "
                        "name this spec"
                    ),
                    target="features/ (add a Source line or a scoped scenario)",
                )
            )
            continue
        findings.append(
            Finding(
                id=f"COV-{requirement}",
                gap_type="missing",
                severity="HIGH",
                authority="spec",
                source_ref=requirement,
                evidence="no scenario carries the tag",
                target=f"features/ (draft from {spec.parent.name}/spec.md)",
            )
        )
    for tag in sorted(scoped_tags - set(requirements)):
        findings.append(
            Finding(
                id=f"TAG-ORPHAN-{tag}",
                gap_type="unrequested",
                severity="MEDIUM",
                authority="spec",
                source_ref=tag,
                evidence=(
                    "tagged in a feature file sourced from this spec, but the "
                    "spec does not define it"
                ),
                target="features/ (retag or renumber)",
            )
        )
    return findings


def cli_surface() -> dict[str, list[str]]:
    """Return each CLI command with its options, read from the Typer app."""
    from typer.main import get_command

    from duckdb_vectors.cli import app

    group = get_command(app)
    return {
        name: sorted({option for param in command.params for option in param.opts})
        for name, command in group.commands.items()
    }


def cli_findings(reference: str, commands: dict[str, list[str]]) -> list[Finding]:
    """Compare the CLI reference page with the registered commands."""
    headings = HEADING.findall(reference)
    documented = set(headings)
    findings: list[Finding] = []
    for name in sorted(set(commands) - documented):
        findings.append(
            Finding(
                id=f"GEN-CLI-MISSING-{name}",
                gap_type="missing",
                severity="MEDIUM",
                authority="code",
                source_ref=f"cli:{name}",
                evidence=f"the command exists but has no `### {name}` section",
                target="documentation/cli-reference.md",
            )
        )
    for name in sorted(documented - set(commands)):
        findings.append(
            Finding(
                id=f"GEN-CLI-STALE-{name}",
                gap_type="contradicts",
                severity="HIGH",
                authority="code",
                source_ref=f"docs:{name}",
                evidence=f"`### {name}` documents a command the CLI does not register",
                target="documentation/cli-reference.md",
            )
        )
    for name in sorted({h for h in headings if headings.count(h) > 1}):
        findings.append(
            Finding(
                id=f"GEN-CLI-DUPLICATE-{name}",
                gap_type="partial",
                severity="LOW",
                authority="code",
                source_ref=f"docs:{name}",
                evidence=f"`### {name}` appears {headings.count(name)} times",
                target="documentation/cli-reference.md",
            )
        )
    if match := COUNT_CLAIM.search(reference):
        claimed = int(match.group(1))
        if claimed != len(commands):
            findings.append(
                Finding(
                    id="GEN-CLI-COUNT",
                    gap_type="contradicts",
                    severity="MEDIUM",
                    authority="code",
                    source_ref="documentation/cli-reference.md",
                    evidence=(
                        f"the description claims {claimed} commands, the CLI "
                        f"registers {len(commands)}"
                    ),
                    target="documentation/cli-reference.md",
                )
            )
    return findings


def schema_findings(expected: str, path: Path) -> list[Finding]:
    """Compare the committed manifest schema with the generated one."""
    actual = path.read_text(encoding="utf-8") if path.exists() else ""
    if actual == expected.rstrip() + "\n":
        return []
    return [
        Finding(
            id="GEN-SCHEMA",
            gap_type="contradicts",
            severity="HIGH",
            authority="code",
            source_ref="manifest",
            evidence=f"{display(path)} differs from `duckdb-vectors config --schema`",
            target=display(path),
        )
    ]


def run_command(args: list[str]) -> CommandResult:
    """Run a check command from the repository root."""
    completed = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    return CommandResult(
        code=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )


def llms_findings(
    run: Callable[[list[str]], CommandResult] = run_command,
) -> list[Finding]:
    """Run the llms.txt check and report a stale generated index."""
    result = run(
        [sys.executable, str(ROOT / "scripts" / "docs_llms_txt.py"), "--check"]
    )
    if result.code == 0:
        return []
    lines = (result.stdout or result.stderr).strip().splitlines()
    return [
        Finding(
            id="GEN-LLMS",
            gap_type="contradicts",
            severity="HIGH",
            authority="code",
            source_ref="documentation/public/llms.txt",
            evidence=lines[0] if lines else "the check failed",
            target="documentation/public/llms.txt (regenerate)",
        )
    ]


def generated_findings(
    documentation: Path,
    run: Callable[[list[str]], CommandResult] = run_command,
) -> list[Finding]:
    """Run every generated-surface detector."""
    from duckdb_vectors.manifest import json_schema_text

    findings = schema_findings(
        json_schema_text(), documentation / "public" / "manifest.schema.json"
    )
    reference = documentation / "cli-reference.md"
    if reference.exists():
        findings += cli_findings(reference.read_text(encoding="utf-8"), cli_surface())
    return findings + llms_findings(run)


def display(path: Path) -> str:
    """Return a path relative to the repository when possible."""
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def read_accepted(text: str) -> dict[str, str]:
    """Read the accepted finding ids and their reasons from a report."""
    match = ACCEPTED_HEADING.search(text)
    if not match:
        return {}
    accepted: dict[str, str] = {}
    for line in text[match.end() :].splitlines():
        if line.startswith("## "):
            break
        if found := ACCEPTED_LINE.match(line.strip()):
            accepted[found.group(1)] = found.group(2).strip() or "accepted"
    return accepted


def merge_accepted(findings: list[Finding], accepted: dict[str, str]) -> list[Finding]:
    """Mark the findings a person accepted, keeping the rest open."""
    return [
        finding.model_copy(update={"status": "accepted"})
        if finding.id in accepted
        else finding
        for finding in findings
    ]


def cell(text: str) -> str:
    """Return text that survives a Markdown table cell."""
    return " ".join(text.split()).replace("|", "\\|")


def render(assessment: Assessment) -> str:
    """Return the convergence report as Markdown."""
    open_findings = [f for f in assessment.findings if f.status != "accepted"]
    verdict = "converged" if not open_findings else f"{len(open_findings)} open"
    lines = [
        f"# Convergence report: {assessment.feature}",
        "",
        "Snapshot written by `python -m scripts.converge`; re-run it after a",
        "change. The spec is the intent, the code and the documentation are",
        "the evidence.",
        "",
        f"**Verdict**: {verdict}",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| Spec | `{assessment.spec}` |",
        f"| Requirements (FR) | {assessment.requirements} |",
        f"| Success criteria (SC) | {assessment.criteria} |",
        f"| Scenarios scanned | {assessment.scenarios} |",
        f"| Scenarios sourced from this spec | {assessment.scoped} |",
        f"| Findings | {len(assessment.findings)} |",
        f"| Accepted | {len(assessment.accepted)} |",
        "",
        "## Findings",
        "",
    ]
    if assessment.findings:
        lines += [
            "| ID | Gap type | Severity | Authority | Source "
            "| Evidence | Target | Status |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for finding in assessment.findings:
            lines.append(
                f"| `{finding.id}` | {finding.gap_type} | {finding.severity} "
                f"| {finding.authority} | {cell(finding.source_ref)} "
                f"| {cell(finding.evidence)} | {cell(finding.target)} "
                f"| {finding.status} |"
            )
    else:
        lines.append("None.")
    lines += ["", "## Accepted", ""]
    if assessment.accepted:
        lines += [
            f"- {finding_id} -- {reason}"
            for finding_id, reason in sorted(assessment.accepted.items())
        ]
    else:
        lines.append(
            "None. Add `- <ID> -- <reason>` here to keep a finding accepted "
            "on the next run."
        )
    return "\n".join(lines) + "\n"


def active_feature(root: Path = ROOT) -> Path | None:
    """Return the feature folder named by ``.specify/feature.json``."""
    path = root / ".specify" / "feature.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return root / data["feature_directory"]


def assess(
    feature_dir: Path,
    features: Path = DEFAULT_FEATURES,
    documentation: Path = DEFAULT_DOCUMENTATION,
    detectors: set[str] | None = None,
    run: Callable[[list[str]], CommandResult] = run_command,
) -> Assessment:
    """Assess one feature folder and merge what a previous run accepted."""
    spec = feature_dir / "spec.md"
    requirements, criteria = spec_ids(spec)
    scenarios = parse_features(features)
    chosen = detectors or {"coverage", "generated"}
    findings: list[Finding] = []
    if "coverage" in chosen:
        findings += coverage_findings(requirements, scenarios, spec)
    if "generated" in chosen:
        findings += generated_findings(documentation, run)
    report = feature_dir / REPORT_NAME
    accepted = (
        read_accepted(report.read_text(encoding="utf-8")) if report.exists() else {}
    )
    return Assessment(
        feature=feature_dir.name,
        spec=display(spec),
        requirements=len(requirements),
        criteria=len(criteria),
        scenarios=len(scenarios),
        scoped=sum(1 for s in scenarios if is_scoped(s.source, scope_keys(spec))),
        findings=merge_accepted(findings, accepted),
        accepted=accepted,
    )


def main(argv: list[str] | None = None) -> int:
    """Run the loop and write the report; see the module docstring."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "feature_dir", nargs="?", type=Path, help="spec folder; default: the active one"
    )
    parser.add_argument("--features", type=Path, default=DEFAULT_FEATURES)
    parser.add_argument("--documentation", type=Path, default=DEFAULT_DOCUMENTATION)
    parser.add_argument("--only", action="append", choices=["coverage", "generated"])
    parser.add_argument("--check", action="store_true", help="report, do not write")
    parser.add_argument("--json", action="store_true", help="print the assessment")
    args = parser.parse_args(argv)
    feature_dir = args.feature_dir or active_feature()
    if feature_dir is None or not (feature_dir / "spec.md").exists():
        print("error: no spec.md; pass a feature folder", file=sys.stderr)
        return 2
    assessment = assess(
        feature_dir,
        features=args.features,
        documentation=args.documentation,
        detectors=set(args.only) if args.only else None,
    )
    if args.json:
        print(assessment.model_dump_json(indent=2))
    else:
        text = render(assessment)
        print(text, end="")
        if not args.check:
            (feature_dir / REPORT_NAME).write_text(text, encoding="utf-8")
    return 0 if all(f.status == "accepted" for f in assessment.findings) else 1


if __name__ == "__main__":
    raise SystemExit(main())
