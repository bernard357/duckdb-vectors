"""Run a static embedding model without loading its table in memory.

A static model, such as ``minishlab/potion-multilingual-128M``, is a table with
one row for each token. The vector of a text is the mean of the rows of its
tokens, at unit length. ONNX Runtime loads the whole table, 512 MB for the
default model, when a text needs a few rows. Here the ONNX file is mapped from
disk instead: the system reads the rows that are used, and can release them.

fastembed 0.10 and later map ``model.safetensors`` themselves. The older ONNX file
is read here, because it is in the caches and in the packages of current users.
The position of the table comes from the headers of the file, and only a graph
with the exact operations of :data:`_OPERATIONS` is accepted. For any other file
:func:`open_static_model` answers ``None``, and the caller keeps ONNX Runtime.
"""

import mmap
import os
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
from pydantic import BaseModel

# The few fields of the ONNX format, in protocol buffers, that lead to the table.
MODEL_GRAPH = 7
GRAPH_NODE = 1
GRAPH_TENSOR = 5
NODE_OPERATION = 4
TENSOR_DIMS = 1
TENSOR_TYPE = 2
TENSOR_RAW_DATA = 9
_FLOAT, _INT64 = 1, 7
_VARINT, _FIXED64, _BYTES, _FIXED32 = 0, 1, 2, 5

# The mean of the rows without one token, then a division by the norm.
_OPERATIONS = (
    "Shape Unsqueeze Cast Equal Shape Concat Reshape Where Gather Mul ReduceSum "
    "ReduceSum Max Div ReduceL2 Clip Concat Expand Div"
).split()
_SMALLEST_NORM = 1e-12

# Texts given to the tokenizer at once, as fastembed does.
_BATCH = 256


class Table(BaseModel):
    """Where the table is in its file, and the token that the mean ignores."""

    offset: int
    rows: int
    dimensions: int
    ignored: int


class Field(NamedTuple):
    """A field of a message: ``key`` to ``end`` with its header."""

    number: int
    value: int
    key: int
    start: int
    end: int


def _number(data: Any, at: int) -> tuple[int, int]:
    """The number at ``at``, and the position after it."""
    value = shift = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, at
        shift += 7


def fields(data: Any, start: int, end: int) -> Iterator[Field]:
    """The fields of a message, without reading the large ones.

    Raises ``ValueError`` or ``IndexError`` when ``data`` is not such a message.
    """
    while start < end:
        header, at = _number(data, start)
        number, kind = header >> 3, header & 7
        value = 0
        if kind == _VARINT:
            value, after = _number(data, at)
        elif kind == _BYTES:
            length, at = _number(data, at)
            after = at + length
        elif kind in (_FIXED64, _FIXED32):
            after = at + (8 if kind == _FIXED64 else 4)
        else:
            raise ValueError("not a message of protocol buffers")
        if after > end:
            raise ValueError("the file is cut")
        yield Field(number, value, start, at, after)
        start = after


class _Tensor(NamedTuple):
    dims: list[int]
    type: int
    data: Field | None


def _tensor(data: Any, tensor: Field) -> _Tensor:
    dims: list[int] = []
    kind, raw = 0, None
    for field in fields(data, tensor.start, tensor.end):
        if field.number == TENSOR_DIMS and data[field.key] & 7 == _VARINT:
            dims.append(field.value)
        elif field.number == TENSOR_DIMS:
            at = field.start
            while at < field.end:
                size, at = _number(data, at)
                dims.append(size)
        elif field.number == TENSOR_TYPE:
            kind = field.value
        elif field.number == TENSOR_RAW_DATA:
            raw = field
    return _Tensor(dims, kind, raw)


def find_table(data: Any) -> Table | None:
    """The table of an ONNX file, or ``None`` when the file has another form."""
    operations: list[str] = []
    tables: list[tuple[int, int, int]] = []
    ignored: list[int] = []
    try:
        for graph in fields(data, 0, len(data)):
            if graph.number != MODEL_GRAPH:
                continue
            for item in fields(data, graph.start, graph.end):
                if item.number == GRAPH_NODE:
                    operations += [
                        bytes(data[field.start : field.end]).decode()
                        for field in fields(data, item.start, item.end)
                        if field.number == NODE_OPERATION
                    ]
                elif item.number == GRAPH_TENSOR:
                    dims, kind, raw = _tensor(data, item)
                    size = raw.end - raw.start if raw else 0
                    if raw and kind == _FLOAT and len(dims) == 2:
                        if size != dims[0] * dims[1] * 4:
                            return None
                        tables.append((raw.start, dims[0], dims[1]))
                    elif raw and kind == _INT64 and not dims and size == 8:
                        value = bytes(data[raw.start : raw.end])
                        ignored.append(int.from_bytes(value, "little", signed=True))
    except (IndexError, ValueError):
        return None
    if operations != _OPERATIONS or len(tables) != 1 or len(ignored) != 1:
        return None
    offset, rows, dimensions = tables[0]
    return Table(offset=offset, rows=rows, dimensions=dimensions, ignored=ignored[0])


class StaticModel:
    """A static model: its table on disk, and its tokenizer in memory."""

    def __init__(self, table: np.ndarray, ignored: int | None, tokenizer: Any) -> None:
        # A plain view: each row read from a memmap would be a memmap too.
        self.table = np.asarray(table)
        self._ignored = ignored
        self._tokenizer = tokenizer
        self.window: int = tokenizer.truncation["max_length"]
        # One tokenizer embeds and counts: the texts are cut here, not by it.
        tokenizer.no_truncation()
        tokenizer.no_padding()

    def _tokens(self, texts: list[str]) -> Iterator[list[int]]:
        for start in range(0, len(texts), _BATCH):
            batch = texts[start : start + _BATCH]
            for encoding in self._tokenizer.encode_batch_fast(
                batch, add_special_tokens=False
            ):
                yield encoding.ids

    def count_tokens(self, texts: list[str]) -> list[int]:
        """The tokens of each text, before any cut."""
        return [len(ids) for ids in self._tokens(texts)]

    def embed(self, texts: list[str]) -> Iterator[np.ndarray]:
        """The vector of each text, in order."""
        for ids in self._tokens(texts):
            # The model cuts the text first, then ignores one token.
            known = [id for id in ids[: self.window] if id != self._ignored]
            mean = self.table[known].sum(axis=0) / max(len(known), 1)
            yield mean / max(float(np.linalg.norm(mean)), _SMALLEST_NORM)


def _shared(path: str, flags: int) -> int:
    """Open a file that others may rename or delete while it is mapped.

    Linux and macOS always allow it. Windows refuses it for a file that Python
    opened, as long as it is mapped: an uninstall would leave the model behind.
    """
    if sys.platform != "win32":
        return os.open(path, flags)
    import ctypes
    import msvcrt
    from ctypes import wintypes

    read, share_all, existing = 0x80000000, 1 | 2 | 4, 3
    create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
    create.restype = wintypes.HANDLE
    create.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    handle = create(str(path), read, share_all, None, existing, 0, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return msvcrt.open_osfhandle(handle, flags)


def open_static_model(
    folder: Path, load_tokenizer: Callable[[], Any]
) -> StaticModel | None:
    """The model of ``folder``, or ``None`` when its ONNX file has another form.

    ``load_tokenizer`` gives the tokenizer of the model, which is slow and large:
    it is called only when the file can be used.
    """
    path = folder / "model.onnx"
    if not path.is_file() or path.stat().st_size == 0:
        return None
    with (
        open(path, "rb", opener=_shared) as file,
        mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data,
    ):
        found = find_table(data)
        if found is None:
            return None
        shape = (found.rows, found.dimensions)
        table = np.memmap(file, "<f4", mode="r", offset=found.offset, shape=shape)
    return StaticModel(table, found.ignored, load_tokenizer())
