"""Steps of the repository indexing scenarios in ``features/`` (issue #141).

The scenarios drive ``index_folder`` with the composite chunker, the hashing
embedder and a temporary database, then read the indexed sources back.
"""

from pathlib import Path

import duckdb
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from duckdb_vectors.chunkers.registry import resolve_chunker
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.indexing import WalkRules
from duckdb_vectors.store import VectorStore

FEATURES = Path(__file__).resolve().parent.parent / "features"
scenarios(str(FEATURES / "a-repository-indexes-its-code.feature"))
scenarios(str(FEATURES / "a-repository-index-skips-vendored-and-secret-files.feature"))


@pytest.fixture
def context(tmp_path):
    return {
        "root": tmp_path / "repo",
        "rules": WalkRules(),
        "db": tmp_path / "vectors.duckdb",
    }


def _write(context, name: str, text: str = "x = 1\n", binary: bool = False) -> Path:
    path = context["root"] / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if binary:
        path.write_bytes(text.encode("latin-1"))
    else:
        path.write_text(text, encoding="utf-8")
    return path


def _index(context) -> None:
    store = VectorStore(db_path=str(context["db"]), backend="hashing")
    try:
        context["report"] = index_folder(
            store,
            context["root"],
            chunker=resolve_chunker("composite"),
            recursive=True,
            rules=context["rules"],
        )
    finally:
        store.close()
    con = duckdb.connect(str(context["db"]), read_only=True)
    try:
        rows = con.execute("SELECT DISTINCT source FROM chunks").fetchall()
    finally:
        con.close()
    context["sources"] = {row[0] for row in rows}


@given("a repository folder with a MATLAB file")
def a_matlab_file(context):
    _write(context, "matlab/analysis.m", "% a comment\nresult = 1;\n")


@given("a repository folder with a JSON file")
def a_json_file(context):
    _write(context, "data/records.json", "[1]\n")


@given(parsers.parse('a repository folder whose .gitignore excludes "{name}"'))
def a_gitignore(context, name):
    _write(context, ".gitignore", f"{name}\n")


@given(parsers.parse('the file "{name}" exists'))
def a_file(context, name):
    _write(context, name)


@given(parsers.parse('a manifest that includes "{name}"'))
def a_manifest_includes(context, name):
    context["rules"] = context["rules"].model_copy(update={"include": (name,)})


@given("a repository folder with a vendored file")
def a_vendored_file(context):
    _write(context, "vendor/lib/foo.js", "export const vendored = true;\n")


@given("a repository folder with a secret file")
def a_secret_file(context):
    _write(context, "credentials.txt", "password = 'fake'\n")


@given("a manifest that includes the secret file")
def a_manifest_includes_the_secret(context):
    context["rules"] = context["rules"].model_copy(
        update={"include": ("credentials.txt",)}
    )


@given("a repository folder with an oversized file and a binary file")
def an_oversized_and_a_binary(context):
    _write(context, "big.txt", "x" * (context["rules"].max_file_bytes + 1))
    _write(context, "image.txt", "text\x00more", binary=True)


@when("the repository is indexed")
def the_repository_is_indexed(context):
    _index(context)


@when("the repository is indexed again")
def the_repository_is_indexed_again(context):
    _index(context)


@when(parsers.parse('the manifest adds "{suffix}" to the text extensions'))
def the_manifest_adds_an_extension(context, suffix):
    extensions = context["rules"].text_extensions | {suffix}
    context["rules"] = context["rules"].model_copy(
        update={"text_extensions": frozenset(extensions)}
    )


@then(parsers.parse('the indexed sources include "{name}"'))
def sources_include(context, name):
    assert name in context["sources"]


@then(parsers.parse('the indexed sources do not include "{name}"'))
def sources_exclude(context, name):
    assert name not in context["sources"]


@then(parsers.parse('the skip counts report {count:d} "{reason}" file'))
def skip_counts(context, count, reason):
    assert context["report"].skipped.get(reason, 0) == count
