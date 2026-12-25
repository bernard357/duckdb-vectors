"""Assess a feature's code, documentation and spec for drift.

The converge loop compares three artifacts: the spec is the intent, the
tests, the feature files and the CLI are the executable truth, and ``documentation/``
is the durable prose. It runs four detectors:

- coverage: ``FR-xxx`` requirements of the spec against the unit tests marked
  ``@pytest.mark.requirement("<spec folder>", "FR-xxx")``, the TypeScript tests
  whose title ends with ``[FR-xxx]``, and the ``@FR-xxx`` tags of the feature
  files, the last two scoped by the ``Source:`` line of each file;
- generated surfaces: the manifest schema, ``llms.txt`` and the CLI reference
  against what the code produces;
- vocabulary: each requirement against the documentation pages that search
  returns for it;
- contradiction: the commands, options, environment variables and paths that
  candidate pages claim, against the CLI, the settings and the filesystem.

It writes ``convergence.md`` beside the spec. Findings are stable ids, and a
line ``- <ID> -- <reason>`` under ``## Accepted`` keeps a finding accepted on
the next run. Exit 0 when nothing is open, 1 when a finding is open, 2 on a
missing input.

Run it with ``python -m scripts.converge``, or ``make converge``.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

from duckdb_vectors.locator import local_path
from scripts.docs_surfaces_check import cli_commands, page_problems

if TYPE_CHECKING:
    from duckdb_vectors.models import SearchResult

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FEATURES = ROOT / "features"
DEFAULT_TESTS = ROOT / "tests"
DEFAULT_TYPESCRIPT = ROOT / "typescript" / "tests"
DEFAULT_DOCUMENTATION = ROOT / "documentation"
FEATURE_FILE = ROOT / ".specify" / "feature.json"
REPORT_NAME = "convergence.md"

TAG = re.compile(r"@([\w.-]+)")
SCENARIO = re.compile(r"^\s*Scenario(?: Outline)?:\s*(.+?)\s*$")
FEATURE = re.compile(r"^\s*Feature:")
SOURCE = re.compile(r"^#\s*Source:\s*(.+?)\s*$")
TYPESCRIPT_SOURCE = re.compile(r"^//\s*Source:\s*(.+?)\s*$", re.MULTILINE)
# ``test("…")``, and ``await t.test("…")`` for a test inside another one.
TYPESCRIPT_TEST = re.compile(
    r"""^\s*(?:await\s+)?(?:\w+\.)?(?:test|it)\(\s*(["'`])(.+?)\1""", re.MULTILINE
)
CITED = re.compile(r"\[([^\[\]]*)\]$")
REQUIREMENT = re.compile(r"\b(FR-\d{3})\b")
REQUIREMENT_LINE = re.compile(r"^\s*-\s+\*\*(FR-\d{3})\*\*:\s*(.+?)\s*$")
SUCCESS = re.compile(r"\b(SC-\d{3})\b")
COUNT_CLAIM = re.compile(r"(\d+) commands")
ACCEPTED_HEADING = re.compile(r"^##\s+Accepted\s*$", re.MULTILINE)
ACCEPTED_LINE = re.compile(r"^-\s+([A-Z][\w-]+)\s*(?:--\s*)?(.*)$")
BACKTICK = re.compile(r"`([^`\n]+)`")
CLI_INVOCATION = re.compile(
    r"^\s*(?:\$\s*)?(?:uv run\s+)?(?:duckdb-vectors|dv)\s+(.+)$"
)
ENV_CLAIM = re.compile(r"\bDUCKDB_VECTORS_[A-Z][A-Z0-9_]*\b")
PATH_CLAIM = re.compile(
    r"`([\w.-]+(?:/[\w.-]+)+\.(?:py|md|feature|json|ya?ml|toml|sql|txt|duckdb))`"
)
PATH_ROOTS = (
    "src/",
    "scripts/",
    "tests/",
    "documentation/",
    "specs/",
    "features/",
    "fixtures/",
)
RUNTIME_ROOTS = ("tmp/", "htmlcov/", ".venv/")
STOPWORDS = {
    "each",
    "every",
    "from",
    "into",
    "must",
    "only",
    "should",
    "system",
    "that",
    "then",
    "this",
    "user",
    "when",
    "with",
}


class Scenario(BaseModel):
    """One Gherkin scenario, or one marked test, with its file and its source."""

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
    tests: int = 0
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


def parse_tests(root: Path) -> list[Scenario]:
    """Return the requirements that the tests under ``root`` cite.

    A test cites them with ``@pytest.mark.requirement("<spec folder>", "FR-xxx")``.
    The mark names the spec, because every spec numbers its requirements from 1.
    """
    cited: list[Scenario] = []
    for path in sorted(root.rglob("test_*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "requirement"
            ):
                continue
            values = [
                item.value
                for item in node.args
                if isinstance(item, ast.Constant) and isinstance(item.value, str)
            ]
            if len(values) > 1:
                cited.append(
                    Scenario(
                        feature=path.relative_to(root).as_posix(),
                        name=f"line {node.lineno}",
                        source=values[0],
                        tags=values[1:],
                    )
                )
    return cited


def parse_typescript_tests(root: Path) -> list[Scenario]:
    """Return the requirements that the TypeScript tests under ``root`` cite.

    The ``// Source:`` comment names the spec, and the title of a test ends with
    its requirements: ``test("reads a slug [FR-014]", ...)``.
    """
    cited: list[Scenario] = []
    for path in sorted(root.rglob("*.test.ts")):
        text = path.read_text(encoding="utf-8")
        source = TYPESCRIPT_SOURCE.search(text)
        if source is None:
            continue
        for match in TYPESCRIPT_TEST.finditer(text):
            found = CITED.search(match.group(2))
            tags = REQUIREMENT.findall(found.group(1)) if found else []
            if tags:
                cited.append(
                    Scenario(
                        feature=path.relative_to(root).as_posix(),
                        name=match.group(2),
                        source=source.group(1),
                        tags=tags,
                    )
                )
    return cited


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
    """Compare the spec's FR ids with those that tests and scenarios cite."""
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
                    target="tests/ (mark a unit test with this spec)",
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
                evidence="no unit test and no scenario cites it",
                target=(
                    "tests/ (mark a unit test), or features/ when it is about "
                    "what an agent does"
                ),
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
                    "cited by a test or a feature file of this spec, but the "
                    "spec does not define it"
                ),
                target="tests/ or features/ (retag or renumber)",
            )
        )
    return findings


def spec_requirements(spec: Path) -> dict[str, str]:
    """Return each FR id the spec defines with its requirement text."""
    requirements: dict[str, str] = {}
    for line in spec.read_text(encoding="utf-8").splitlines():
        if match := REQUIREMENT_LINE.match(line):
            requirements.setdefault(match.group(1), match.group(2))
    return requirements


def key_terms(text: str) -> list[str]:
    """Return the distinctive terms of a requirement, lowercase.

    Backticked identifiers come first, then acronyms, CamelCase names and
    words with a digit. A requirement with none falls back to its longest
    words.
    """
    terms: list[str] = []
    for span in BACKTICK.findall(text):
        terms.extend(re.findall(r"[A-Za-z_][\w.-]*", span))
    for word in re.findall(r"\b[A-Za-z][\w.-]*\b", text):
        if any(char.isupper() for char in word[1:]) or any(
            char.isdigit() for char in word
        ):
            terms.append(word)
    if not terms:
        words = [
            word
            for word in re.findall(r"\b[a-z]{5,}\b", text.lower())
            if word not in STOPWORDS
        ]
        terms = sorted(words, key=len, reverse=True)[:3]
    return unique(
        [
            term.lower()
            for term in terms
            if len(term) > 2 and term.lower() not in STOPWORDS
        ]
    )


def documentation_database(embeddings: str | None = None) -> Path:
    """Return the documentation index file of an embeddings model."""
    from duckdb_vectors.config import Settings

    model = embeddings or Settings().backend
    return ROOT / "tmp" / f"converge-documentation-{slug(model)}.duckdb"


def candidate_pages(
    requirements: dict[str, str],
    documentation: Path,
    database: Path,
    embeddings: str | None = None,
    top_k: int = 3,
) -> dict[str, list[SearchResult]]:
    """Index ``documentation`` and return the top pages of each requirement."""
    from duckdb_vectors import VectorStore, index_folder, resolve_chunker
    from duckdb_vectors.config import Settings

    settings = Settings(
        db_path=str(database),
        embeddings=embeddings,
    )
    store = VectorStore(settings=settings)
    try:
        index_folder(
            store,
            documentation,
            chunker=resolve_chunker("markdown"),
            recursive=True,
            exclude=[documentation / "public"],
        )
        return {
            fr: store.query(text, top_k=top_k)
            for fr, text in requirements.items()
            if text
        }
    finally:
        store.close()


def vocabulary_findings(
    requirements: dict[str, str],
    candidates: dict[str, list[SearchResult]],
    documentation: Path | None = None,
) -> list[Finding]:
    """Report each requirement that no top candidate page mentions."""
    findings: list[Finding] = []
    for fr, text in requirements.items():
        terms = key_terms(text)
        if not terms:
            continue
        results = candidates.get(fr, [])
        corpus = " ".join(page_texts(results, documentation)).lower()
        if any(term in corpus for term in terms):
            continue
        evidence = (
            f"none of the top {len(results)} pages mentions {', '.join(terms[:3])}"
            if results
            else "the documentation index returned no page"
        )
        if results:
            evidence += (
                f"; closest: documentation/{local_path(results[0].chunk.locator)}"
            )
        findings.append(
            Finding(
                id=f"VOC-{fr}",
                gap_type="partial",
                severity="LOW",
                authority="spec",
                source_ref=fr,
                evidence=evidence,
                target="documentation/ (add a page or amend the requirement)",
            )
        )
    return findings


def page_texts(results: list[SearchResult], documentation: Path | None) -> list[str]:
    """Return each page a result names, falling back to the chunk text."""
    texts: list[str] = []
    for source in unique([local_path(result.chunk.locator) for result in results]):
        path = documentation / source if documentation is not None else None
        if path is not None and path.is_file():
            texts.append(path.read_text(encoding="utf-8"))
        else:
            texts.extend(
                result.chunk.text
                for result in results
                if local_path(result.chunk.locator) == source
            )
    return texts


def cli_findings(reference: str, capabilities: list[str]) -> list[Finding]:
    """Compare the CLI reference page with the registered commands."""
    targets = {
        "missing": ("GEN-CLI-MISSING", "missing", "MEDIUM", "code", "cli:{name}"),
        "stale": ("GEN-CLI-STALE", "contradicts", "HIGH", "code", "docs:{name}"),
        "duplicate": ("GEN-CLI-DUPLICATE", "partial", "LOW", "code", "docs:{name}"),
    }
    evidences = {
        "missing": "the command exists but has no `### {name}` section",
        "stale": "`### {name}` documents a command the CLI does not register",
        "duplicate": "`### {name}` appears {count} times",
    }
    findings: list[Finding] = []
    for problem in page_problems("cli", reference, capabilities):
        prefix, gap_type, severity, authority, source = targets[problem.kind]
        findings.append(
            Finding(
                id=f"{prefix}-{problem.name}",
                gap_type=gap_type,
                severity=severity,
                authority=authority,
                source_ref=source.format(name=problem.name),
                evidence=evidences[problem.kind].format(
                    name=problem.name, count=problem.count
                ),
                target="documentation/cli-reference.md",
            )
        )
    if match := COUNT_CLAIM.search(reference):
        claimed = int(match.group(1))
        if claimed != len(capabilities):
            findings.append(
                Finding(
                    id="GEN-CLI-COUNT",
                    gap_type="contradicts",
                    severity="MEDIUM",
                    authority="code",
                    source_ref="documentation/cli-reference.md",
                    evidence=(
                        f"the description claims {claimed} commands, the CLI "
                        f"registers {len(capabilities)}"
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
        findings += cli_findings(reference.read_text(encoding="utf-8"), cli_commands())
    return findings + llms_findings(run)


def cli_options() -> set[str]:
    """Return every option the CLI accepts, global or per command."""
    from typer.main import get_command

    from duckdb_vectors.cli import app

    group = get_command(app)
    options = {"--help", "--version"}
    for params in [group.params, *(item.params for item in group.commands.values())]:
        for param in params:
            options.update(param.opts)
    return options


def invocations(text: str) -> list[str]:
    """Return the CLI invocations a page shows as inline code or shell lines.

    Prose is not a command: the text after a bare ``duckdb-vectors`` mention,
    such as "on demand", is only read inside a fence or on a ``$`` line.
    """
    shown = BACKTICK.findall(text)
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        elif in_fence or line.lstrip().startswith("$ "):
            shown.append(line)
    found = [match.group(1) for item in shown if (match := CLI_INVOCATION.match(item))]
    return [re.split(r"\s(?:&&|\|\||\||;)\s", item)[0] for item in found]


def slug(text: str) -> str:
    """Return a finding-id fragment built from ``text``."""
    return re.sub(r"[^\w]+", "-", text).strip("-")


def environment_variables() -> set[str]:
    """Return the ``DUCKDB_VECTORS_*`` names the package reads.

    The settings table holds the documented keys; the source scan adds the
    names read directly, such as ``LOCK_TIMEOUT`` or ``VECTOR_SQL``.
    """
    from duckdb_vectors.config import ENV_PREFIX, SETTING_KEYS

    names = {
        f"{ENV_PREFIX}{name}"
        for env_names, _, _ in SETTING_KEYS.values()
        for name in env_names
    }
    literal = re.compile(rf"\b{ENV_PREFIX}[A-Z][A-Z0-9_]*\b")
    read = re.compile(r'_env\("([A-Z][A-Z0-9_]*)"\)')
    for path in (ROOT / "src" / "duckdb_vectors").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        names.update(literal.findall(text))
        names.update(f"{ENV_PREFIX}{name}" for name in read.findall(text))
    return names


def claim_findings(
    source: str,
    text: str,
    commands: set[str],
    options: set[str],
    variables: set[str],
    root: Path = ROOT,
) -> list[Finding]:
    """Check the claims of one page against the code.

    ``commands`` and ``options`` are the CLI surface, ``variables`` the
    environment variables the code reads, and ``root`` the folder the claimed
    paths are resolved from. Only the options of an invocation are checked, so
    a flag of another tool on the same line is left alone.
    """
    page = Path(source).stem
    findings: list[Finding] = []
    seen: set[tuple[str, str]] = set()

    def add(kind: str, claim: str, severity: str, evidence: str) -> None:
        if (kind, claim) in seen:
            return
        seen.add((kind, claim))
        findings.append(
            Finding(
                id=f"DOC-{kind}-{slug(page)}-{slug(claim.lstrip('-'))}",
                gap_type="contradicts",
                severity=severity,
                authority="code",
                source_ref=f"docs:{source}",
                evidence=evidence,
                target=source,
            )
        )

    for invocation in invocations(text):
        words = invocation.split()
        command = words[0] if words else ""
        if command and not command.startswith("-") and command not in commands:
            add(
                "CLI",
                command,
                "MEDIUM",
                f"`{command}` is not a CLI command",
            )
        for option in re.findall(r"--[a-z][\w-]+", invocation):
            if option not in options:
                add(
                    "OPTION",
                    option,
                    "MEDIUM",
                    f"`{option}` is not an option of the CLI",
                )
    for variable in unique(ENV_CLAIM.findall(text)):
        if variable not in variables:
            add(
                "ENV",
                variable,
                "LOW",
                f"`{variable}` is not read by the code",
            )
    for path in unique(PATH_CLAIM.findall(text)):
        if not path.startswith(PATH_ROOTS) or path.startswith(RUNTIME_ROOTS):
            continue
        if any(char in path for char in "<>{}$*"):
            continue
        if not (root / path).exists():
            add("PATH", path, "LOW", f"`{path}` does not exist")
    return findings


def contradiction_findings(
    candidates: dict[str, list[SearchResult]],
    documentation: Path = DEFAULT_DOCUMENTATION,
) -> list[Finding]:
    """Check the claims of the candidate pages against the code."""
    pages: dict[str, str] = {}
    for results in candidates.values():
        for result in results:
            source = local_path(result.chunk.locator)
            pages[source] = pages.get(source, "") + "\n" + result.chunk.text
    commands = set(cli_commands())
    options = cli_options()
    variables = environment_variables()
    findings: list[Finding] = []
    for source, text in sorted(pages.items()):
        findings += claim_findings(
            display(documentation / source),
            text,
            commands,
            options,
            variables,
        )
    return findings


def semantic_findings(
    requirements: dict[str, str],
    documentation: Path,
    database: Path,
    embeddings: str | None = None,
    detectors: set[str] | None = None,
) -> list[Finding]:
    """Run the vocabulary and contradiction passes on one documentation index."""
    chosen = detectors or {"vocabulary", "contradiction"}
    candidates = candidate_pages(
        requirements, documentation, database, embeddings=embeddings
    )
    findings: list[Finding] = []
    if "vocabulary" in chosen:
        findings += vocabulary_findings(requirements, candidates, documentation)
    if "contradiction" in chosen:
        findings += contradiction_findings(candidates, documentation=documentation)
    return findings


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
        f"| Unit tests that cite this spec | {assessment.tests} |",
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
    embeddings: str | None = None,
    database: Path | None = None,
    tests: Path = DEFAULT_TESTS,
    typescript: Path = DEFAULT_TYPESCRIPT,
) -> Assessment:
    """Assess one feature folder and merge what a previous run accepted."""
    spec = feature_dir / "spec.md"
    requirements, criteria = spec_ids(spec)
    scenarios = parse_features(features)
    keys = scope_keys(spec)
    # A mark always names its spec: one for another spec says nothing here.
    marked = [*parse_tests(tests), *parse_typescript_tests(typescript)]
    cited = [test for test in marked if is_scoped(test.source, keys)]
    chosen = detectors or {"coverage", "generated", "vocabulary", "contradiction"}
    findings: list[Finding] = []
    if "coverage" in chosen:
        findings += coverage_findings(requirements, [*scenarios, *cited], spec)
    if "generated" in chosen:
        findings += generated_findings(documentation, run)
    if chosen & {"vocabulary", "contradiction"}:
        findings += semantic_findings(
            spec_requirements(spec),
            documentation,
            database or documentation_database(embeddings),
            embeddings=embeddings,
            detectors=chosen,
        )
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
        scoped=sum(1 for s in scenarios if is_scoped(s.source, keys)),
        tests=len(cited),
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
    parser.add_argument("--tests", type=Path, default=DEFAULT_TESTS)
    parser.add_argument("--typescript", type=Path, default=DEFAULT_TYPESCRIPT)
    parser.add_argument("--documentation", type=Path, default=DEFAULT_DOCUMENTATION)
    parser.add_argument(
        "--docs-db",
        type=Path,
        help=(
            "database of the documentation index; "
            "default: tmp/converge-documentation-<model>.duckdb"
        ),
    )
    parser.add_argument(
        "--embeddings",
        help="embeddings model of the documentation index; default: the configured one",
    )
    parser.add_argument(
        "--only",
        action="append",
        choices=["coverage", "generated", "vocabulary", "contradiction"],
    )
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
        tests=args.tests,
        typescript=args.typescript,
        documentation=args.documentation,
        detectors=set(args.only) if args.only else None,
        embeddings=args.embeddings,
        database=args.docs_db or documentation_database(args.embeddings),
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
