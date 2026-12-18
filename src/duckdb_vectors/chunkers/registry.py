"""Resolve a chunker string to a :class:`Chunker` instance.

A chunker string is either a bare name (``"markdown"``) or a ``name:variant``
pair. Factories are registered by name; the variant (the part after the first
colon) is passed through to the factory. The markdown chunker reads options
from it, such as ``markdown:max_depth=5``. The composite passes each option of
its own variant to the chunker that declared it at registration, and the other
options to the chunkers that declared none, so
``composite:max_depth=5,drop_repeated_lines=false`` cuts Markdown pages at H5
and keeps the running headers and footers of PDF pages in a mixed folder.

Contributors add their own splitters by calling :func:`register_chunker` with a
factory, keeping the core free of heavy dependencies.
"""

from collections.abc import Callable

from duckdb_vectors.chunkers.base import Chunker
from duckdb_vectors.chunkers.filesystem import FilesystemChunker
from duckdb_vectors.chunkers.pdf import PdfChunker

ChunkerFactory = Callable[[str | None], Chunker]

_REGISTRY: dict[str, ChunkerFactory] = {}
_OPTIONS: dict[str, frozenset[str]] = {}


def register_chunker(
    name: str, factory: ChunkerFactory, options: frozenset[str] | None = None
) -> None:
    """Register a chunker factory under ``name``.

    The factory receives the variant string (the part after the first colon in
    the chunker spec) or ``None`` when no variant is given. ``options`` names
    the variant keys the chunker reads, so that the composite gives it these
    keys only; a chunker that declares none gets every key no other claims.
    """
    _REGISTRY[name] = factory
    if options is None:
        _OPTIONS.pop(name, None)
    else:
        _OPTIONS[name] = frozenset(options)


def _variant_for(name: str, variant: str | None, claimed: frozenset[str]) -> str:
    """The items of a composite variant that go to the chunker ``name``."""
    items = [item for item in (variant or "").split(",") if item.strip()]

    def key(item: str) -> str:
        return item.partition("=")[0].strip()

    if name in _OPTIONS:
        return ",".join(item for item in items if key(item) in _OPTIONS[name])
    return ",".join(item for item in items if key(item) not in claimed)


def resolve_chunker(spec: str) -> Chunker:
    """Resolve a chunker spec such as ``"markdown"``.

    Raises ``ValueError`` for an unknown chunker name, listing the registered
    names to aid discovery.
    """
    name, _, variant = spec.partition(":")
    factory = _REGISTRY.get(name)
    if factory is None:
        known = ", ".join(sorted(_REGISTRY)) or "(none)"
        raise ValueError(f"Unknown chunker '{name}'. Registered chunkers: {known}.")
    return factory(variant or None)


def _markdown_factory(variant: str | None) -> Chunker:
    from duckdb_vectors.chunkers.markdown import MarkdownChunker

    return MarkdownChunker.from_variant(variant)


def _pdf_factory(variant: str | None) -> Chunker:
    return PdfChunker.from_variant(variant)


def _html_factory(variant: str | None) -> Chunker:
    from duckdb_vectors.chunkers.html import HtmlChunker

    return HtmlChunker.from_variant(variant)


def _text_factory(variant: str | None) -> Chunker:
    from duckdb_vectors.chunkers.text import TextChunker

    return TextChunker.from_variant(variant)


def _code_factory(variant: str | None) -> Chunker:
    from duckdb_vectors.chunkers.code import CodeChunker

    return CodeChunker.from_variant(variant)


def _office_factory(variant: str | None) -> Chunker:
    from duckdb_vectors.chunkers.office import OfficeChunker

    return OfficeChunker.from_variant(variant)


def _mail_factory(variant: str | None) -> Chunker:
    from duckdb_vectors.chunkers.mail import MailChunker

    return MailChunker.from_variant(variant)


def _xml_factory(variant: str | None) -> Chunker:
    from duckdb_vectors.chunkers.xml import XmlChunker

    return XmlChunker.from_variant(variant)


def resolve_filesystem_chunkers(
    variant: str | None = None,
    exclude: frozenset[str] = frozenset({"composite"}),
) -> list[tuple[str, FilesystemChunker]]:
    """Resolve every registered filesystem chunker with its share of ``variant``.

    ``exclude`` drops the names a caller must not recurse into: the composite
    excludes itself, and the mail chunker excludes itself and the composite.
    The names come back with the instances so a caller can read the options a
    chunker declared. The list is sorted by name, so it is deterministic
    regardless of registration order.
    """
    claimed = frozenset().union(*_OPTIONS.values())
    members: list[tuple[str, FilesystemChunker]] = []
    for name in sorted(_REGISTRY):
        if name in exclude:
            continue
        own = _variant_for(name, variant, claimed)
        chunker = resolve_chunker(f"{name}:{own}" if own else name)
        if isinstance(chunker, FilesystemChunker):
            members.append((name, chunker))
    return members


def _composite_factory(variant: str | None) -> Chunker:
    """Build a composite over every other real format chunker.

    Members are every currently-registered chunker except ``composite`` itself
    (to avoid infinite recursion), resolved through the registry and kept only
    when they are :class:`FilesystemChunker` instances. That filter includes
    ``markdown`` and ``pdf`` and excludes test-only entries that are not
    filesystem chunkers, keeping the composite deterministic regardless of
    registration order.
    """
    from duckdb_vectors.chunkers.composite import CompositeChunker

    members = resolve_filesystem_chunkers(variant)
    claimed = frozenset().union(*_OPTIONS.values())
    keys = [
        item.partition("=")[0].strip()
        for item in (variant or "").split(",")
        if item.strip()
    ]
    flexible = any(name not in _OPTIONS for name, _ in members)
    unclaimed = [key for key in keys if key not in claimed]
    if unclaimed and not flexible:
        raise ValueError(f"unknown composite chunker option {unclaimed[0]!r}")
    return CompositeChunker([chunker for _, chunker in members])


register_chunker(
    "markdown",
    _markdown_factory,
    options=frozenset({"max_depth", "overlap_words"}),
)
register_chunker(
    "html",
    _html_factory,
    options=frozenset({"drop_tags", "max_depth", "overlap_words"}),
)
register_chunker("pdf", _pdf_factory, options=PdfChunker.options)
register_chunker(
    "code",
    _code_factory,
    options=frozenset({"max_words", "overlap_words"}),
)
register_chunker(
    "text",
    _text_factory,
    options=frozenset({"target_words", "overlap_words"}),
)
register_chunker("mail", _mail_factory, options=frozenset({"attachments"}))
register_chunker(
    "xml",
    _xml_factory,
    options=frozenset({"section_tags", "max_depth", "target_words", "overlap_words"}),
)
register_chunker(
    "office",
    _office_factory,
    options=frozenset({"max_depth", "overlap_words"}),
)
register_chunker("composite", _composite_factory)
