"""Cut the default embedding model down to a few rows, for the tests.

Run once (committed output lives in ``fixtures/static-model/``). The graph of
``model.onnx`` is the one of ``minishlab/potion-multilingual-128m-onnx`` (MIT
licence), byte for byte, except its table: 500,353 rows become one row for each
word of ``WORDS``, drawn under a fixed seed. ONNX Runtime runs the small file as
it runs the real one, so a test can compare another loader with it, with no
download. The tokenizer splits on spaces and knows these words only.

Usage (from the repo root), with the folder that holds the real ``model.onnx``:

    $ UV_NO_SYNC=1 uv run python -m scripts.make_static_model_fixture FOLDER
"""

import json
import sys
from pathlib import Path

import numpy as np

from duckdb_vectors.embedders.static_table import (
    GRAPH_TENSOR,
    MODEL_GRAPH,
    TENSOR_DIMS,
    TENSOR_RAW_DATA,
    fields,
    find_table,
)

OUT = Path(__file__).resolve().parent.parent / "fixtures" / "static-model"
WORDS = ["[PAD]", "[UNK]", "backup", "keys", "night", "page", "sauvegarde", "клю́ч"]
SEED = 195
VARINT, BYTES = 0, 2


def number(value: int) -> bytes:
    """A number as protocol buffers write it, 7 bits in each byte."""
    head = b""
    while value > 127:
        head += bytes([value & 127 | 128])
        value >>= 7
    return head + bytes([value])


def message(field: int, content: bytes) -> bytes:
    return number(field << 3 | BYTES) + number(len(content)) + content


def shrink(data: bytes, rows: np.ndarray) -> bytes:
    """The ONNX file ``data`` with ``rows`` in place of its table."""
    table = find_table(data)
    if table is None:
        raise SystemExit("this model.onnx is not a static model of the known form")

    def tensor(start: int, end: int) -> bytes:
        content = b"".join(
            number(TENSOR_DIMS << 3 | VARINT) + number(size) for size in rows.shape
        )
        for field in fields(data, start, end):
            if field.number == TENSOR_RAW_DATA:
                content += message(TENSOR_RAW_DATA, rows.astype("<f4").tobytes())
            elif field.number != TENSOR_DIMS:
                content += data[field.key : field.end]
        return content

    def graph(start: int, end: int) -> bytes:
        content = b""
        for field in fields(data, start, end):
            if field.number == GRAPH_TENSOR and field.start < table.offset < field.end:
                content += message(GRAPH_TENSOR, tensor(field.start, field.end))
            else:
                content += data[field.key : field.end]
        return content

    return b"".join(
        message(MODEL_GRAPH, graph(field.start, field.end))
        if field.number == MODEL_GRAPH
        else data[field.key : field.end]
        for field in fields(data, 0, len(data))
    )


def tokenizer() -> dict:
    special = {
        "single_word": False,
        "lstrip": False,
        "rstrip": False,
        "normalized": False,
        "special": True,
    }
    return {
        "version": "1.0",
        "truncation": None,
        "padding": None,
        "added_tokens": [
            {"id": row, "content": WORDS[row], **special} for row in (0, 1)
        ],
        "normalizer": {"type": "Lowercase"},
        "pre_tokenizer": {"type": "WhitespaceSplit"},
        "post_processor": None,
        "decoder": None,
        "model": {
            "type": "WordLevel",
            "vocab": {word: row for row, word in enumerate(WORDS)},
            "unk_token": "[UNK]",
        },
    }


def main(source: Path) -> None:
    table = find_table((source / "model.onnx").read_bytes())
    width = table.dimensions if table else 0
    rows = np.random.default_rng(SEED).normal(size=(len(WORDS), width))
    OUT.mkdir(parents=True, exist_ok=True)
    data = (source / "model.onnx").read_bytes()
    (OUT / "model.onnx").write_bytes(shrink(data, rows))
    config = {"model_max_length": 8, "pad_token": "[PAD]", "unk_token": "[UNK]"}
    for name, content in [
        ("tokenizer.json", tokenizer()),
        ("tokenizer_config.json", config),
    ]:
        text = json.dumps(content, ensure_ascii=False, indent=2)
        (OUT / name).write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
