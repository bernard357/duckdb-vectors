"""``assess-skos`` and ``assess-topics``: propose the vocabulary of a collection.

SKOS concepts and topics are the two annotations that need a reference
vocabulary before a page can be matched against it, and a vocabulary written
from memory, before the pages are read, is either generic enough to match
nothing or shaped by what its author already believes the collection says. The
assess pass reads the pages, proposes candidates with the evidence for each, and
leaves the decision to a person.

Both commands are deterministic: no model runs, no page is edited, and the same
folder gives the same proposal on every run. Both write a dot file at the root
of the pages, which the chunkers, the sidebar and the Markdown lint ignore, and
both refuse to replace a curated file without ``--force``. ``--check`` validates
the vocabulary in use instead of proposing one, which is what ``make lint-skos``
and ``make lint-topics`` run.
"""

from pathlib import Path
from typing import TYPE_CHECKING

import typer

from duckdb_vectors.cli._app import app
from duckdb_vectors.cli._common import (
    OUTPUT_OPTION,
    SKOS_SCHEME_OPTION,
    OutputFormat,
    chunking_of,
    emit,
    excluded,
    exit_with,
    manifest_with_key,
    pages_of,
    say,
    settings_for,
    state_of,
    usage_errors,
    walk_of,
)
from duckdb_vectors.config import resolve_setting

if TYPE_CHECKING:
    from duckdb_vectors.annotation.assessment import Proposal
    from duckdb_vectors.skos import Scheme

SCHEME_COMMENT = (
    "# The SKOS concept scheme: annotate writes the concepts of each section,\n"
    "# index resolves their labels into $.skos.labels[*], $.skos.broader[*] and\n"
    "# $.skos.narrower[*]."
)
TOPICS_COMMENT = (
    "# The topic vocabulary: annotate writes the topics of each section, and\n"
    "# prefix.fields projects them, such as 'topics: $.topics[*]'."
)


def _root(ctx: typer.Context, folder: str | None) -> Path:
    """The folder to assess: the argument, else the pages of the manifest."""
    with usage_errors():
        return pages_of(ctx, folder)


def _check_root(ctx: typer.Context, folder: str | None) -> Path:
    """The folder a check looks in: never a usage error, since a check only reads."""
    if folder is not None:
        return Path(folder).expanduser()
    manifest = state_of(ctx).manifest()
    return Path(manifest.pages) if manifest else Path.cwd()


def _set_scheme(ctx: typer.Context, section: str, target: Path, comment: str) -> bool:
    """Add ``<section>.scheme`` to a manifest that exists; returns whether it did."""
    manifest = state_of(ctx).manifest()
    if manifest is None or manifest.path is None:
        return False
    import os

    relative = os.path.relpath(target.resolve(), manifest.folder)
    text = manifest.path.read_text(encoding="utf-8")
    updated = manifest_with_key(text, section, Path(relative).as_posix(), comment)
    if updated is None:
        say(f"{manifest.path} already has a {section} section; left unchanged")
        return False
    manifest.path.write_text(updated, encoding="utf-8")
    say(f"set {section}.scheme in {manifest.path}")
    return True


def _check_scheme(
    ctx: typer.Context, flag: str | None, root: Path, output: OutputFormat
) -> None:
    """Load the scheme in use, or the one of ``root``, and report its findings."""
    from duckdb_vectors.labels import assigned_labels
    from duckdb_vectors.skos import (
        SCHEME_NAME,
        SkosError,
        find_scheme,
        load_scheme,
    )

    manifest = state_of(ctx).manifest()
    path = resolve_setting("skos_scheme", flag, manifest).value
    if not path:
        found = find_scheme(root)
        path = str(found) if found else str(root / SCHEME_NAME)
    if not Path(path).is_file():
        say(f"{path}: no SKOS scheme; propose one with `duckdb-vectors assess-skos`")
        exit_with(1)
        return
    try:
        scheme = load_scheme(path)
    except SkosError as error:
        say(str(error))
        exit_with(1)
        return
    findings = [str(finding) for finding in scheme.check()]
    findings += [
        f"{page}: is assigned {name!r}, which the scheme does not define"
        for page, name in (
            assigned_labels(root, "concept", **walk_of(ctx)) if root.is_dir() else ()
        )
        if scheme.expand(name) not in scheme.concepts
    ]
    for finding in findings:
        say(finding)
    sections, frequent = _frequent_concepts(ctx, scheme, root)
    for item in frequent:
        say(
            f"{item['concept']}: tags {item['share']:.0%} of {sections} sections; "
            "list it under projection.exclude of the policy to keep it out of "
            "the embeddings"
        )
    say(f"{len(scheme.concepts)} concepts, {len(findings)} findings")
    emit(
        {
            "scheme": path,
            "concepts": len(scheme.concepts),
            "findings": findings,
            "sections": sections,
            "frequent": frequent,
        },
        output,
    )
    exit_with(1 if findings else 0)


def _frequent_concepts(
    ctx: typer.Context, scheme: "Scheme", root: Path
) -> tuple[int, list[dict]]:
    """The sections of ``root``, and the projected concepts that tag too many.

    A warning, not a finding: the share above which a concept stops telling
    sections apart depends on the collection, and the policy decides.
    """
    from duckdb_vectors.annotation.skos import concept_shares

    if not root.is_dir():
        return 0, []
    chunking = chunking_of(ctx)
    sections, counts = concept_shares(
        root, scheme, chunking.options(), excluded(ctx), **walk_of(ctx)
    )
    if not sections:
        return 0, []
    limit = scheme.policy.projection.max_share
    excluded_names = {scheme.compact(iri) for iri in scheme.excluded()}
    return sections, [
        {"concept": name, "sections": count, "share": round(count / sections, 3)}
        for name, count in counts.items()
        if count / sections > limit and name not in excluded_names
    ]


def _write(
    ctx: typer.Context,
    root: Path,
    section: str,
    files: dict[Path, str],
    draft: str,
    force: bool,
    dry_run: bool,
    comment: str,
    report: dict,
    output: OutputFormat,
) -> None:
    """Print a proposal, or write it; a curated file is never replaced silently."""
    existing = [target for target in files if target.exists()]
    if dry_run:
        typer.echo(draft, nl=False)
        emit({**report, "dry_run": True}, output)
        return
    if existing and not force:
        say(f"{existing[0]} exists; here is the proposal, nothing written")
        typer.echo(draft, nl=False)
        say("curate that file, or replace it with --force")
        exit_with(1)
        return
    for target, text in files.items():
        target.write_text(text, encoding="utf-8")
        say(f"wrote {target}")
    updated = _set_scheme(ctx, section, next(iter(files)), comment)
    emit(
        {**report, "files": [str(path) for path in files], "manifest_updated": updated},
        output,
    )


def _weigh(ctx: typer.Context, root: Path, proposal: "Proposal") -> None:
    """Show the clusters behind each candidate, when they are current."""
    from duckdb_vectors.annotation.assessment import Cluster, weigh_clusters
    from duckdb_vectors.drafts import (
        current_draft,
        passages_of_groups,
        terms_of_groups,
    )
    from duckdb_vectors.freshness import read_record
    from duckdb_vectors.store import VectorStore

    settings = settings_for(ctx)
    clusters = None
    if Path(settings.db_path).is_file():
        with usage_errors(), VectorStore(settings=settings) as store:
            record = read_record(store)
            # Another folder can have a database at the same default path.
            ours = record is not None and Path(record.folder) == root.resolve()
            if ours and (name := current_draft(store._con)):
                texts = passages_of_groups(store._con, name)
                clusters = [
                    Cluster(
                        id=f"{name}/{number}",
                        terms=terms,
                        passages=texts.get(number, []),
                    )
                    for number, terms in terms_of_groups(store._con, name).items()
                ]
    if clusters is None:
        say(
            "There are no current clusters: run duckdb-vectors explore to see which "
            "subjects the proposal leaves out"
        )
        return
    weigh_clusters(proposal, clusters)
    uncovered = proposal.uncovered or []
    say(
        f"{len(clusters) - len(uncovered)} of {len(clusters)} clusters are covered; "
        "no name for:"
        if uncovered
        else f"Every one of the {len(clusters)} clusters is covered"
    )
    for cluster in uncovered:
        say(f"  {cluster.id}: {', '.join(cluster.terms)}")


def _summary(proposal, kind: str) -> dict:
    seen = proposal.uncovered is not None
    more: dict = {}
    if seen:
        more["uncovered_clusters"] = [
            {"id": item.id, "passages": len(item.passages), "terms": item.terms}
            for item in proposal.uncovered
        ]
    return {
        "pages": proposal.pages,
        kind: [
            {
                "label": candidate.label,
                "aliases": candidate.aliases,
                "pages": len(candidate.pages),
                "kinds": candidate.kinds,
                **({"clusters": candidate.clusters} if seen else {}),
            }
            for candidate in proposal.candidates
        ],
        "matched": len(proposal.matched),
        "unmatched": proposal.unmatched,
        "folded": proposal.folded,
        **more,
    }


@app.command("assess-skos")
def assess_skos(
    ctx: typer.Context,
    folder: str | None = typer.Argument(
        None,
        help="Folder of pages to assess (default: the pages of the manifest, "
        "else this folder).",
    ),
    name: str | None = typer.Option(
        None,
        "--name",
        help="Name in the namespace urn:local:<name>: (default: the folder name).",
    ),
    check: bool = typer.Option(
        False,
        "--check",
        help="Check the scheme in use against its policy instead. Exit 1 on a finding.",
    ),
    force: bool = typer.Option(
        False, "--force", help="Replace a curated .skos.ttl and .skos.yaml."
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print the proposal, write nothing."
    ),
    language: str | None = typer.Option(
        None,
        "--language",
        help="Language tag of the labels, such as fr (default: the language of "
        "the pages).",
    ),
    template: bool = typer.Option(
        False,
        "--template",
        hidden=True,
        help="Write the blank scheme of the deprecated init-skos.",
    ),
    skos_scheme: str | None = SKOS_SCHEME_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Propose the SKOS concept scheme of a collection, from its pages.

    The proposal is deterministic: candidates come from the front matter, the
    titles, the headings, the bold terms and the link targets, with the pages
    each one covers and the spelling variants folded into aliases. After explore,
    the report also shows the clusters that each concept covers, and those that
    no concept names. It is bounded
    to 20 concepts of a depth of three, and a person curates it. The labels carry
    the language of the pages, from their front matter or their frequent words,
    unless --language names it. When the pages have curated topics, in
    topics.scheme or .topics.yaml, every topic becomes a concept with its id,
    aliases and description, and only the hierarchy is left to add. The scheme goes
    to .skos.ttl and its policy to .skos.yaml, at the root of the pages; an
    existing file is printed, never replaced, without --force.
    """
    from duckdb_vectors.annotation import assessment
    from duckdb_vectors.annotation.topics import load_topics
    from duckdb_vectors.skos import (
        POLICY_NAME,
        SCHEME_NAME,
        policy_template,
        scheme_template,
        slug,
    )

    root = _check_root(ctx, folder) if check else _root(ctx, folder)
    if check:
        _check_scheme(ctx, skos_scheme, root, output)
        return
    label = slug(name or root.resolve().name)
    if template:
        files = {
            root / SCHEME_NAME: scheme_template(label),
            root / POLICY_NAME: policy_template(label),
        }
        _write(
            ctx,
            root,
            "skos",
            files,
            files[root / SCHEME_NAME],
            force,
            dry_run,
            SCHEME_COMMENT,
            {"template": True, "name": label},
            output,
        )
        return
    if not root.is_dir():
        raise typer.BadParameter(f"{root}: not a folder")
    topics_path = _topics_path(ctx, root)
    with usage_errors():
        topics = load_topics(topics_path) if topics_path else None
        proposal = assessment.assess_skos(
            root, exclude=excluded(ctx), topics=topics, **walk_of(ctx)
        )
    if proposal.pages == 0:
        say(f"{root}: no pages found; nothing to assess")
        exit_with(1)
        return
    if topics_path:
        say(f"Seeded the concepts from the curated topics of {topics_path}")
    if language and not assessment.LANGUAGE_TAG.match(language):
        raise typer.BadParameter(f"{language}: not a language tag, such as fr")
    language = language or proposal.language
    draft = assessment.scheme_turtle(proposal, label, language)
    say(
        f"Proposed {len(proposal.candidates)} concepts from {proposal.pages} pages; "
        f"{len(proposal.unmatched)} pages match no concept; "
        f"{proposal.folded} aliases folded"
    )
    _weigh(ctx, root, proposal)
    _write(
        ctx,
        root,
        "skos",
        {
            root / SCHEME_NAME: draft,
            root / POLICY_NAME: policy_template(label, language),
        },
        draft,
        force,
        dry_run,
        SCHEME_COMMENT,
        _summary(proposal, "concepts"),
        output,
    )


@app.command("assess-topics")
def assess_topics(
    ctx: typer.Context,
    folder: str | None = typer.Argument(
        None,
        help="Folder of pages to assess (default: the pages of the manifest, "
        "else this folder).",
    ),
    max_topics: int = typer.Option(
        20,
        "--max-topics",
        min=1,
        max=50,
        help="The bound of the proposed list: a vocabulary that covers every "
        "page with everything retrieves nothing.",
    ),
    check: bool = typer.Option(
        False,
        "--check",
        help="Check the vocabulary in use instead: its shape, and the page topics "
        "it does not define. Exit 1 on a finding.",
    ),
    force: bool = typer.Option(
        False, "--force", help="Replace a curated .topics.yaml."
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print the proposal, write nothing."
    ),
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Propose the topic vocabulary of a collection, from its pages.

    The proposal is deterministic and needs no model: candidates come from the
    front matter, the titles, the headings, the bold terms and the link targets,
    each with the pages it covers, and spelling variants fold into aliases.
    After explore, the report also shows the clusters that each topic covers, and
    those that no topic names, with their terms. The list is bounded to
    --max-topics, and a person curates it. It goes to .topics.yaml, at the root of
    the pages; an existing file is printed, never replaced, without --force.
    """
    from duckdb_vectors.annotation import assessment
    from duckdb_vectors.annotation.topics import TOPICS_NAME

    root = _check_root(ctx, folder) if check else _root(ctx, folder)
    if check:
        _check_topics(ctx, root, output)
        return
    if not root.is_dir():
        raise typer.BadParameter(f"{root}: not a folder")
    with usage_errors():
        proposal = assessment.assess_topics(
            root, max_topics, excluded(ctx), **walk_of(ctx)
        )
    if proposal.pages == 0:
        say(f"{root}: no pages found; nothing to assess")
        exit_with(1)
        return
    draft = assessment.topics_yaml(proposal)
    say(
        f"Proposed {len(proposal.candidates)} topics from {proposal.pages} pages; "
        f"{len(proposal.unmatched)} pages match no label; "
        f"{proposal.folded} aliases folded"
    )
    _weigh(ctx, root, proposal)
    _write(
        ctx,
        root,
        "topics",
        {root / TOPICS_NAME: draft},
        draft,
        force,
        dry_run,
        TOPICS_COMMENT,
        _summary(proposal, "topics"),
        output,
    )


def _topics_path(ctx: typer.Context, root: Path) -> Path | None:
    """The curated topics of the pages: ``topics.scheme``, else ``.topics.yaml``."""
    from duckdb_vectors.annotation.topics import find_topics

    path = resolve_setting("topics_scheme", None, state_of(ctx).manifest()).value
    if path and Path(path).is_file():
        return Path(path)
    return find_topics(root)


def _check_topics(ctx: typer.Context, root: Path, output: OutputFormat) -> None:
    """Validate the vocabulary in use, and the page topics it does not define."""
    from duckdb_vectors.annotation.documents import documents, read_front_matter
    from duckdb_vectors.annotation.topics import (
        TOPICS_NAME,
        TopicsError,
        find_topics,
        load_topics,
        topics_of,
    )
    from duckdb_vectors.labels import assigned_labels

    manifest = state_of(ctx).manifest()
    path = resolve_setting("topics_scheme", None, manifest).value
    if not path:
        found = find_topics(root)
        path = str(found) if found else str(root / TOPICS_NAME)
    if not Path(path).is_file():
        say(
            f"{path}: no topic vocabulary; propose one with "
            "`duckdb-vectors assess-topics`"
        )
        exit_with(1)
        return
    try:
        topics = load_topics(path)
    except TopicsError as error:
        say(str(error))
        exit_with(1)
        return
    known = {
        " ".join(text.lower().split())
        for topic in topics.topics
        for text in (topic.label, *topic.aliases)
    }
    findings: list[str] = []
    for page in documents(root, excluded(ctx), **walk_of(ctx)):
        for value in topics_of(read_front_matter(page.read_text(encoding="utf-8"))):
            if " ".join(value.lower().split()) not in known:
                findings.append(
                    f"{page}: topics names {value!r}, which the vocabulary "
                    "does not define"
                )
    findings += [
        f"{page}: is assigned {label!r}, which the vocabulary does not define"
        for page, label in assigned_labels(root, "topic", **walk_of(ctx))
        if " ".join(label.lower().split()) not in known
    ]
    for finding in findings:
        say(finding)
    say(f"{len(topics.topics)} topics, {len(findings)} findings")
    emit(
        {"vocabulary": path, "topics": len(topics.topics), "findings": findings}, output
    )
    exit_with(1 if findings else 0)


@app.command("init-skos")
def init_skos(
    ctx: typer.Context,
    folder: str | None = typer.Argument(
        None,
        help="Root of the knowledge base (default: the folder of the manifest, "
        "else this folder).",
    ),
    name: str | None = typer.Option(
        None,
        "--name",
        help="Name in the namespace urn:local:<name>: (default: the folder name).",
    ),
    check: bool = typer.Option(
        False,
        "--check",
        help="Check the scheme in use against its policy instead. Exit 1 on a finding.",
    ),
    skos_scheme: str | None = SKOS_SCHEME_OPTION,
    output: OutputFormat = OUTPUT_OPTION,
) -> None:
    """Deprecated: write a blank scheme; use `assess-skos`, which reads the pages.

    It stays for one release as `assess-skos --template`, and writes the dot
    files .skos.ttl and .skos.yaml like it does.
    """
    say(
        "init-skos is deprecated: use `duckdb-vectors assess-skos`, which proposes "
        "a scheme from the pages. It is removed in a later release."
    )
    assess_skos(
        ctx,
        folder,
        name=name,
        check=check,
        force=False,
        dry_run=False,
        language=None,
        template=True,
        skos_scheme=skos_scheme,
        output=output,
    )
