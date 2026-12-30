"""The file-selection rules of a repository walk.

A repository holds code, configuration, vendored dependencies, build output
and secrets, next to the documents a knowledge base was built for. This module
decides which files a walk keeps:

- the text suffixes and filenames a text chunker claims;
- the ``.gitignore`` files of the tree, which always exclude, silently;
- the names that start with a dot, which hold settings, caches and state;
- the manifest's ``ignore``, ``include`` and ``secrets`` patterns;
- the size cap and the binary sniff.

Precedence, strongest first: ``.gitignore``, secrets, ``include``, dot names,
``ignore``. An include re-includes a path that the ignore list or its dot skipped,
but never one that ``.gitignore`` or the secret list skipped. The module
depends on neither the chunkers nor the manifest, so both can use it.

Patterns follow the common gitignore syntax: ``#`` comments, blank lines, ``!``
negation, a trailing ``/`` for directories, anchoring when the pattern holds a
``/``, and ``*``, ``**``, ``?`` and character classes. Global git excludes and
``.git/info/exclude`` are out of scope.
"""

import logging
import mimetypes
import os
import re
from collections.abc import Callable, Iterable, Iterator
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, field_validator

logger = logging.getLogger(__name__)

DEFAULT_TEXT_EXTENSIONS: tuple[str, ...] = (
    ".py",
    ".rb",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".swift",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".cxx",
    ".hpp",
    ".hh",
    ".hxx",
    ".cs",
    ".php",
    ".sh",
    ".sql",
    ".m",
    ".f",
    ".for",
    ".f77",
    ".f90",
    ".f95",
    ".f03",
    ".f08",
    ".ada",
    ".adb",
    ".ads",
    ".asm",
    ".s",
    ".a51",
    ".jovial",
    ".j73",
    ".jov",
    ".plm",
    ".toml",
    ".yaml",
    ".yml",
    ".ini",
    ".cfg",
    ".conf",
)
"""Code and configuration suffixes the text chunker claims by default.

``.m`` is MATLAB, and also Objective-C; the text chunker is language-agnostic,
so both index as text. ``.json`` is left out on purpose: knowledge-base
folders often carry JSON state files, so a collection that wants it adds it.
``.xml`` is left out too: the XML chunker claims it, and a collection that
wants the raw markup indexed as text adds it back. ``.asm``, ``.s``, ``.a51``,
``.jovial``, ``.j73``, ``.jov`` and ``.plm`` are the legacy engineering and
avionics suffixes; no tree-sitter grammar claims them, so they index as text.
``.inc`` is left out because many languages share it.
"""

DEFAULT_TEXT_FILENAMES: tuple[str, ...] = (
    "Dockerfile",
    "Makefile",
    "LICENSE",
    ".gitignore",
)
"""Extensionless classics that index as text."""

DEFAULT_IGNORES: tuple[str, ...] = (
    "venv",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    "target",
    "vendor",
    "*.lock",
    "package-lock.json",
    "*.min.*",
    "*.map",
    "*.duckdb",
    "*.duckdb.wal",
)
"""Vendored, generated and cached paths skipped, and the database.

Names that start with a dot, such as ``.git`` or the manifest, have a rule of
their own in :class:`RepositoryWalk`. The ``indexing.ignore`` of a manifest adds
to this list; :attr:`WalkRules.ignore` is the whole list.
"""

DEFAULT_SECRETS: tuple[str, ...] = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "id_rsa*",
    "id_ed25519*",
    "id_ecdsa*",
    ".npmrc",
    ".netrc",
    ".pypirc",
    "credentials",
    "credentials.*",
    "secrets.yaml",
    "secrets.yml",
)
"""Files that are never indexed, even when the include list asks for them."""

DEFAULT_MAX_FILE_BYTES = 5 * 1024 * 1024
"""The default size cap of one file: 5 MiB. ``0`` disables the cap."""

BINARY_SNIFF_BYTES = 8192
"""How many leading bytes the binary sniff reads."""

MAX_REPORTED_SKIPS = 100
"""How many skipped files the index report names before it only counts them."""


class SkipReason(StrEnum):
    """Why the walk left a file out, as counted in the index report."""

    GITIGNORED = "gitignored"
    IGNORED = "ignored"
    HIDDEN = "hidden"
    SECRET = "secret"
    TOO_LARGE = "too_large"
    BINARY = "binary"
    UNREADABLE = "unreadable"
    INVALID_NOTE = "invalid_note"


class RefusedFileError(ValueError):
    """A file that a chunker read, and that is not what its folder holds.

    Unlike an unreadable file, it keeps nothing in the index.
    """

    def __init__(self, reason: SkipReason, message: str) -> None:
        self.reason = reason
        super().__init__(message)


class SkippedFile(BaseModel):
    """One file the walk refused, as named in the index report.

    A sub-folder that could not be listed is named too, as ``unreadable``, and
    ``.`` is the indexed folder itself. So is a mail archive that was read without
    one of its messages. ``path`` is relative to the indexed
    folder, in ``/`` form on every system, like the ``source`` of a chunk.
    ``size`` is the file size in bytes when it was known, else ``0``.
    """

    path: str
    size: int
    reason: SkipReason


def list_files(
    root: Path, recursive: bool = True, unread: list[Path] | None = None
) -> list[Path]:
    """Every file under ``root``, sorted, in one directory scan.

    One ``os.scandir`` pass per directory: the entry type and its attributes
    come from the directory read instead of a separate ``stat`` per entry,
    which is what a network share charges for. A symlinked directory is not
    followed (as ``Path.glob("**/*")`` does not), while a symlink to a file is
    kept (as ``Path.is_file()`` follows it).

    A folder that cannot be listed, or an entry whose type cannot be read, is
    left out of the listing and added to ``unread`` when it is given, so the
    caller can tell files it did not see from files that were deleted.
    """
    root = Path(root)
    missed = unread if unread is not None else []
    found: list[Path] = []
    stack = [root]
    while stack:
        directory = stack.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if recursive:
                                stack.append(Path(entry.path))
                        elif entry.is_file():
                            found.append(Path(entry.path))
                    except OSError:
                        missed.append(Path(entry.path))
        except OSError:
            missed.append(directory)
    return sorted(found)


def _chain(rel: str, is_dir: bool) -> Iterator[tuple[str, bool]]:
    """Yield every prefix of ``rel``, ancestors first, with its directory flag."""
    parts = rel.split("/")
    for index in range(1, len(parts)):
        yield "/".join(parts[:index]), True
    yield rel, is_dir


def _translate(pattern: str) -> str:
    """Translate a gitignore glob into a regular expression fragment."""
    out: list[str] = []
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "*":
            if pattern.startswith("**", index):
                if pattern.startswith("/", index + 2):
                    out.append("(?:.*/)?")
                    index += 3
                else:
                    out.append(".*")
                    index += 2
            else:
                out.append("[^/]*")
                index += 1
        elif char == "?":
            out.append("[^/]")
            index += 1
        elif char == "[":
            end = pattern.find("]", index + 1)
            if end == -1:
                out.append(re.escape(char))
                index += 1
            else:
                body = pattern[index + 1 : end]
                if body.startswith("!"):
                    body = "^" + body[1:]
                out.append(f"[{body}]")
                index = end + 1
        else:
            out.append(re.escape(char))
            index += 1
    return "".join(out)


class _Pattern:
    """One gitignore-style line, compiled to a path regular expression."""

    __slots__ = ("negated", "dir_only", "regex")

    def __init__(self, line: str) -> None:
        self.negated = line.startswith("!")
        if self.negated:
            line = line[1:]
        elif line.startswith(("\\#", "\\!")):
            line = line[1:]
        line = line.rstrip()
        self.dir_only = line.endswith("/")
        line = line.rstrip("/")
        anchored = "/" in line
        line = line.removeprefix("/")
        body = _translate(line)
        if anchored:
            expression = f"^{body}$"
        else:
            expression = f"^(?:.*/)?{body}$"
        try:
            self.regex = re.compile(expression)
        except re.error:  # a malformed class in the pattern: match it literally
            self.regex = re.compile(re.escape(line))

    @classmethod
    def parse(cls, line: str) -> "_Pattern | None":
        """The pattern of ``line``, or ``None`` for a blank or a comment."""
        stripped = line.rstrip()
        if not stripped or stripped.startswith("#"):
            return None
        return cls(stripped)

    def matches(self, rel: str, is_dir: bool) -> bool:
        """Whether this pattern matches ``rel``, a posix path under its base."""
        if self.dir_only and not is_dir:
            return False
        return self.regex.match(rel) is not None


class _Patterns:
    """An ordered list of gitignore-style patterns, for one base folder."""

    def __init__(self, lines: Iterable[str]) -> None:
        self._patterns = [
            pattern for pattern in map(_Pattern.parse, lines) if pattern is not None
        ]

    def decide(self, rel: str, is_dir: bool) -> bool | None:
        """The polarity of the last pattern that matches ``rel``, or ``None``."""
        state: bool | None = None
        for pattern in self._patterns:
            if pattern.matches(rel, is_dir):
                state = not pattern.negated
        return state

    def matches(self, rel: str, is_dir: bool) -> bool:
        """Whether ``rel`` or an ancestor is matched, the last rule winning.

        A negation below an excluded directory does not re-include it, as in
        git: the directory itself must be re-included first.
        """
        state = False
        for prefix, prefix_is_dir in _chain(rel, is_dir):
            decision = self.decide(prefix, prefix_is_dir)
            if decision is None or (state and not decision):
                continue
            state = decision
        return state


class GitIgnore:
    """The patterns of one ``.gitignore``, anchored at the folder holding it."""

    def __init__(self, base: str, lines: Iterable[str]) -> None:
        self.base = base
        self.patterns = _Patterns(lines)

    def decide(self, rel: str, is_dir: bool) -> bool | None:
        """The polarity of the last matching pattern for ``rel``, or ``None``."""
        if not self.base:
            local = rel
        else:
            prefix = self.base + "/"
            if not rel.startswith(prefix):
                return None
            local = rel[len(prefix) :]
        return self.patterns.decide(local, is_dir)


class WalkRules(BaseModel):
    """What a repository walk keeps: text kinds, patterns and the size cap."""

    text_extensions: frozenset[str] = frozenset(DEFAULT_TEXT_EXTENSIONS)
    text_filenames: frozenset[str] = frozenset(DEFAULT_TEXT_FILENAMES)
    ignore: tuple[str, ...] = DEFAULT_IGNORES
    include: tuple[str, ...] = ()
    secrets: tuple[str, ...] = DEFAULT_SECRETS
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES
    memory: str | None = None
    """The memory folder, relative to the root: its own name may have a dot."""

    @field_validator("max_file_bytes")
    @classmethod
    def _cap(cls, value: int) -> int:
        if value < 0:
            raise ValueError("must be at least 0; 0 disables the cap")
        return value

    def text(self, path: Path) -> bool:
        """Whether ``path`` has a text suffix or a classic text filename."""
        return (
            path.suffix.lower() in self.text_extensions
            or path.name in self.text_filenames
        )

    def textual(self, path: Path) -> bool:
        """Whether ``path`` is read as text, and so has a size cap and a sniff."""
        if self.text(path):
            return True
        return (mimetypes.guess_type(str(path))[0] or "").startswith("text/")


class RepositoryWalk:
    """The walk rules applied to the files of one repository folder."""

    def __init__(
        self,
        root: Path,
        rules: WalkRules,
        entries: Iterable[Path] | None = None,
    ) -> None:
        self.root = Path(root)
        self.rules = rules
        self._ignore = _Patterns(rules.ignore)
        self._include = _Patterns(rules.include)
        self._secrets = _Patterns(rules.secrets)
        self._gitignores = self._load_gitignores(entries)

    def _load_gitignores(
        self, entries: Iterable[Path] | None = None
    ) -> list[GitIgnore]:
        """Every ``.gitignore`` of the tree, root first, then by depth.

        ``entries``, when given, is the file listing of the run: the
        ``.gitignore`` files are picked from it instead of globbing the tree a
        second time.
        """
        if entries is None:
            candidates: Iterable[Path] = sorted(self.root.glob("**/.gitignore"))
        else:
            candidates = (path for path in entries if path.name == ".gitignore")
        found: list[GitIgnore] = []
        for path in candidates:
            if not path.is_file():
                continue
            base = path.parent.relative_to(self.root).as_posix()
            base = "" if base == "." else base
            try:
                lines = path.read_text(encoding="utf-8", errors="replace")
            except OSError:  # pragma: no cover - a race on a removed file
                continue
            found.append(GitIgnore(base, lines.splitlines()))
        found.sort(
            key=lambda item: (item.base.count("/") if item.base else -1, item.base)
        )
        return found

    def _gitignored(self, rel: str, is_dir: bool) -> bool:
        """Whether ``rel`` or an ancestor is excluded by a ``.gitignore``."""
        state = False
        for prefix, prefix_is_dir in _chain(rel, is_dir):
            decision: bool | None = None
            for gitignore in self._gitignores:
                found = gitignore.decide(prefix, prefix_is_dir)
                if found is not None:
                    decision = found
            if decision is None or (state and not decision):
                continue
            state = decision
        return state

    def _hidden(self, rel: str, is_dir: bool) -> list[tuple[str, bool]]:
        """The prefixes of ``rel`` whose own name starts with a dot.

        The memory folder and the folders above it are left out, on the way to
        the memory only.
        """
        memory = self.rules.memory or ""
        inside = memory and f"{rel}/".startswith(f"{memory}/")
        above = is_dir and f"{memory}/".startswith(f"{rel}/")
        spared = len(memory.split("/")) if inside else 0
        if above:
            return []
        return [
            prefix
            for index, prefix in enumerate(_chain(rel, is_dir))
            if index >= spared and prefix[0].rsplit("/", 1)[-1].startswith(".")
        ]

    def _included(self, rel: str, is_dir: bool) -> bool:
        """Whether the include list re-includes ``rel`` and its excluded parents."""
        if not self._include.matches(rel, is_dir):
            return False
        if not all(self._include.matches(*item) for item in self._hidden(rel, is_dir)):
            return False
        for prefix, prefix_is_dir in _chain(rel, is_dir):
            ignored = self._ignore.matches(prefix, prefix_is_dir)
            if ignored and not self._include.matches(prefix, prefix_is_dir):
                return False
        return True

    def reason(self, path: Path, is_dir: bool = False) -> SkipReason | None:
        """Why the walk skips ``path`` by pattern, or ``None`` when it keeps it."""
        rel = Path(path).relative_to(self.root).as_posix()
        if self._gitignored(rel, is_dir):
            return SkipReason.GITIGNORED
        secret = self._secrets.matches(rel, is_dir)
        included = self._included(rel, is_dir)
        if secret:
            if included:
                logger.warning(
                    "%s: asked for by indexing.include but excluded as a secret", rel
                )
            return SkipReason.SECRET
        if included:
            return None
        if self._hidden(rel, is_dir):
            return SkipReason.HIDDEN
        if self._ignore.matches(rel, is_dir):
            return SkipReason.IGNORED
        return None

    def content_reason(self, path: Path) -> SkipReason | None:
        """Why the walk skips ``path`` by content, or ``None`` when it keeps it.

        The size cap is checked first, from the file metadata, so an oversized
        file is never read; a cap of ``0`` disables the check. Then the first
        bytes are sniffed for a NUL byte, which marks a binary file whatever
        its suffix says. A UTF-16 text file holds NUL bytes too, and is skipped
        in this first step.
        """
        try:
            cap = self.rules.max_file_bytes
            if cap and path.stat().st_size > cap:
                return SkipReason.TOO_LARGE
            with path.open("rb") as stream:
                head = stream.read(BINARY_SNIFF_BYTES)
        except OSError:  # pragma: no cover - a race on a removed file
            return None
        return SkipReason.BINARY if b"\x00" in head else None

    def select(
        self,
        paths: Iterable[Path],
        claims: Callable[[Path], bool],
        textual: Callable[[Path], bool] | None = None,
        skip: Callable[[Path, SkipReason], None] | None = None,
    ) -> list[Path]:
        """The ``paths`` that ``claims`` accepts and that every rule keeps, in order.

        ``textual`` tells the files that have a size cap and a binary sniff, by
        default :meth:`WalkRules.textual`. ``skip`` is called for each claimed file
        that a rule leaves out, with the reason.
        """
        textual = textual or self.rules.textual
        kept: list[Path] = []
        for path in paths:
            if not claims(path):
                continue
            reason = self.reason(path)
            if reason is None and textual(path):
                reason = self.content_reason(path)
            if reason is None:
                kept.append(path)
            elif skip is not None:
                skip(path, reason)
        return kept


def walk_files(
    root: Path,
    claims: Callable[[Path], bool],
    rules: WalkRules | None = None,
    recursive: bool = True,
) -> list[Path]:
    """The files under ``root`` that ``claims`` accepts and that an index keeps.

    The annotation and the evaluation list their pages with it, so they read the
    files that ``index`` reads. ``rules`` are the shipped ones by default.
    """
    root = Path(root)
    entries = list_files(root, recursive)
    walk = RepositoryWalk(root, rules or WalkRules(), entries=entries)
    return walk.select(entries, claims)
