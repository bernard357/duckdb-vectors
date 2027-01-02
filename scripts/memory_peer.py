"""Call the MCP tools of a knowledge base from another program, as Python answers.

The tests of ``typescript/`` use it as the other writer of a memory (#203). Each line
of the input is a call, and each line of the output is its answer:

    $ echo '{"tool": "recall", "arguments": {}}' | python -m scripts.memory_peer FOLDER

``FOLDER`` holds the manifest. The tool ``index`` runs to its end here, and answers
its report.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from development.memory_testing import call_tool, forget_settings, serve_memory
from duckdb_vectors import VectorStore, index_folder
from duckdb_vectors.manifest import load_manifest


def index(root: Path) -> dict[str, Any]:
    """Index the pages, as ``duckdb-vectors index`` does."""
    manifest = load_manifest(root)
    with VectorStore(manifest=manifest) as store:
        report = index_folder(store, store.settings.pages, rules=manifest.walk_rules())
    return {"answer": json.loads(report.model_dump_json())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    root = parser.parse_args().folder
    forget_settings()
    server = serve_memory(root)
    for line in sys.stdin:
        call = json.loads(line)
        if call["tool"] == "index":
            result = index(root)
        else:
            result = call_tool(server, call["tool"], call.get("arguments", {}))
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
