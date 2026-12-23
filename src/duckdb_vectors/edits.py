"""Edit the YAML files of people in place, and replace files at once.

Comments, order and layout stay. Each edit is parsed again and compared with
what it should give, and a file that cannot be edited safely is refused.
"""

import contextlib
import os
import stat
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from duckdb_vectors.annotation.documents import dump_yaml


class LabelError(ValueError):
    """Labels or a vocabulary that cannot be written; the message says why."""


def is_inside(path: Path, folder: Path) -> bool:
    return path.resolve().is_relative_to(folder.resolve())


def read_text(path: Path) -> str:
    """The text of ``path`` with its own line ends, or an empty text."""
    try:
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return ""


def replace_file(path: Path, text: str) -> None:
    """Replace ``path`` by ``text`` at once; a link keeps pointing to its file."""
    path = path.resolve()
    draft = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(draft, "xb") as file:
            file.write(text.encode("utf-8"))
        if path.exists():
            os.chmod(draft, stat.S_IMODE(path.stat().st_mode))
        os.replace(draft, path)
    except BaseException:
        with contextlib.suppress(OSError):
            draft.unlink(missing_ok=True)
        raise


def with_lines_of(text: str, added: str) -> str:
    """``added`` with the line ends of ``text``."""
    return added.replace("\n", "\r\n") if "\r\n" in text else added


def top_mapping(text: str) -> yaml.MappingNode | None:
    """The top mapping of a YAML text, or ``None`` when it is empty.

    Raises:
        LabelError: the text does not parse, or is not a mapping.
    """
    try:
        node = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as error:
        raise LabelError("the file does not parse") from error
    if node is None or (isinstance(node, yaml.ScalarNode) and node.value == ""):
        return None
    if not isinstance(node, yaml.MappingNode):
        raise LabelError("the file is not a mapping")
    return node


def load_mapping(text: str) -> dict[Any, Any]:
    """The content of a YAML mapping, empty for an empty text.

    Raises:
        LabelError: the text does not parse, is not a mapping, or holds a value
            that cannot be read, such as an impossible date.
    """
    top_mapping(text)
    try:
        return yaml.safe_load(text) or {}
    except (yaml.YAMLError, ValueError) as error:
        raise LabelError("the file has a value that cannot be read") from error


def value_of(mapping: yaml.Node | None, name: str) -> tuple[Any, Any] | None:
    """The nodes of the key ``name`` and of its value."""
    for key, value in mapping.value if isinstance(mapping, yaml.MappingNode) else []:
        if key.value == name:
            return key, value
    return None


def _content_end(text: str, start: int, end: int) -> int:
    """Where the content of a block ends, before the comments that follow it."""
    lines = text[start:end].splitlines(keepends=True)
    while lines and (not lines[-1].strip() or lines[-1].startswith("#")):
        lines.pop()
    return start + len("".join(lines))


def set_block(text: str, name: str, value: Mapping[str, Any]) -> str:
    """``text`` with its top key ``name`` set to ``value``, or without it.

    Raises:
        LabelError: the layout of the text does not allow it.
    """
    root = top_mapping(text)
    before = load_mapping(text)
    expected = {key: item for key, item in before.items() if key != name}
    block = ""
    if value:
        expected[name] = dict(value)
        block = with_lines_of(text, dump_yaml({name: dict(value)}))
    held = value_of(root, name)
    if held is None:
        separator = "" if not text or text.endswith("\n") else "\n"
        edited = text + with_lines_of(text, separator) + block
    else:
        start = held[0].start_mark.index
        later = [key.start_mark.index for key, _ in root.value if root]  # type: ignore[union-attr]
        end = min((index for index in later if index > start), default=len(text))
        edited = text[:start] + block + text[_content_end(text, start, end) :]
    verify(edited, expected)
    return edited


def verify(text: str, expected: Any) -> None:
    """Check that ``text`` gives ``expected``.

    Raises:
        LabelError: it does not, so the edit would damage the file.
    """
    try:
        same = load_mapping(text) == expected
    except LabelError:
        same = False
    if not same:
        raise LabelError("the layout of the file does not allow a safe change")


def flow(value: Any) -> str:
    """``value`` as YAML on one line; plain words stay without quotes."""
    if isinstance(value, dict):
        inner = ", ".join(f"{key}: {flow(item)}" for key, item in value.items())
        return f"{{{inner}}}"
    if isinstance(value, list):
        return f"[{', '.join(flow(item) for item in value)}]"
    dumped = yaml.safe_dump(
        [value], default_flow_style=True, allow_unicode=True, width=10**9
    )
    return dumped.strip()[1:-1]


def insert(text: str, at: int, added: str) -> str:
    return text[:at] + with_lines_of(text, added) + text[at:]


def line_end(text: str, at: int) -> int:
    """The start of the line after the one that holds ``at``."""
    found = text.find("\n", at)
    return len(text) if found < 0 else found + 1


def append_to_sequence(
    text: str, node: Any, items: list[str], inline: list[str]
) -> str:
    """Add entries at the end of a YAML list, in the layout of the list.

    ``items`` are the lines of each entry for a list with dashes, and ``inline``
    the same entries for a list between brackets.
    """
    if node.flow_style:
        at = node.end_mark.index - 1
        joined = ", ".join(inline)
        if node.value:
            at = node.value[-1].end_mark.index
            joined = f", {joined}"
        return insert(text, at, joined)
    end = _content_end(text, node.start_mark.index, _block_end(text, node))
    margin = " " * node.start_mark.column
    lines = "".join(
        f"{margin}{'- ' if number == 0 else '  '}{line}\n"
        for item in items
        for number, line in enumerate(item.splitlines())
    )
    newline = "" if text[:end].endswith("\n") else "\n"
    return insert(text, end, newline + lines)


def _block_end(text: str, node: Any) -> int:
    """The end of the last line of a block, which its mark may put later."""
    last = node
    while getattr(last, "value", None) and not isinstance(last, yaml.ScalarNode):
        if last.flow_style:
            break
        last = last.value[-1]
        if isinstance(last, tuple):
            last = last[1]
    if isinstance(last, yaml.ScalarNode) and last.style in ("|", ">"):
        return int(last.end_mark.index)
    return line_end(text, last.end_mark.index)
