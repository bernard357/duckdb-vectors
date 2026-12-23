"""Choosing the sections of a group that fit a label best."""

import asyncio
import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from duckdb_vectors import drafts
from duckdb_vectors.config import Settings
from duckdb_vectors.indexer import index_folder
from duckdb_vectors.labels import LabelError, Target
from duckdb_vectors.mcp_server import build_server
from duckdb_vectors.store import VectorStore
from duckdb_vectors.strength import Selection, is_cut, select


@pytest.fixture
def store(tmp_path):
    """One group of eight sections; the first four are close to its centre."""
    with VectorStore(db_path=str(tmp_path / "s.duckdb"), backend="hashing") as opened:
        opened.add_texts(
            [f"d{number}.md:0" for number in range(8)],
            [f"text {number}" for number in range(8)],
            [
                {"locator": f"file://d{number}.md", "section_path": f"d{number}/part"}
                for number in range(8)
            ],
        )
        con = opened._con
        con.execute(drafts._SCHEMA)
        for name, kind in (("parts", "facets"), ("pages", "categories")):
            con.execute(
                "INSERT INTO cluster_drafts VALUES (?, ?, now()::TIMESTAMP, '{}', "
                "'', '[]')",
                [name, kind],
            )
            for number in range(8):
                section = f"d{number}/part" if kind == "facets" else None
                con.execute(
                    "INSERT INTO cluster_members VALUES (?, 1, ?, ?, ?)",
                    [name, f"file://d{number}.md", section, number + 1],
                )
        yield opened


def aim(store, *close):
    """Vectors where only the sections of ``close`` point at the label."""
    size = store._con.execute("SELECT len(embedding) FROM chunks LIMIT 1").fetchone()[0]
    label = [1.0] + [0.0] * (size - 1)
    other = [0.0, 1.0] + [0.0] * (size - 2)
    for number in range(8):
        store._con.execute(
            f"UPDATE chunks SET embedding = ?::FLOAT[{size}] WHERE chunk_id = ?",
            [label if number in close else other, f"d{number}.md:0"],
        )
    return label


def names(targets):
    return [target.locator.removeprefix("file://d")[0] for target in targets]


@pytest.mark.requirement("170-knowledge-loop", "FR-031")
def test_both_signals_choose_the_sections(store):
    # 1 is near the centre and fits the label; 7 fits it, far from the centre.
    found = select(store._con, "parts/1", aim(store, 1, 7))
    assert names(found.kept) == ["1", "0"]
    assert found.left_out == 6


@pytest.mark.requirement("170-knowledge-loop", "FR-031")
def test_the_share_can_change(store):
    label = aim(store)
    assert names(select(store._con, "parts/1", label, 0.5).kept) == list("0123")
    whole = select(store._con, "parts/1", label, 1)
    assert (len(whole.kept), whole.left_out) == (8, 0)


@pytest.mark.requirement("170-knowledge-loop", "FR-031")
def test_one_section_is_always_kept(store):
    assert names(select(store._con, "parts/1", aim(store), 0.01).kept) == ["0"]


@pytest.mark.requirement("170-knowledge-loop", "FR-016")
def test_the_same_request_chooses_the_same_sections(store):
    label = aim(store, 2, 3)
    assert select(store._con, "parts/1", label) == select(store._con, "parts/1", label)


@pytest.mark.requirement("170-knowledge-loop", "FR-032")
def test_the_examples_go_from_the_best_to_the_weakest(store):
    found = select(store._con, "parts/1", aim(store), 1, shown=3)
    assert [item["target"] for item in found.examples] == [
        f"file://d{number}.md#d{number}/part" for number in (0, 4, 7)
    ]
    assert found.examples[0]["text"] == "text 0"


@pytest.mark.requirement("170-knowledge-loop", "FR-032")
def test_few_sections_are_shown_once(store):
    found = select(store._con, "parts/1", aim(store), 0.25, shown=6)
    assert len(found.examples) == len(found.kept) == 2


@pytest.mark.requirement("170-knowledge-loop", "FR-031")
def test_only_a_group_of_sections_is_cut(store):
    assert is_cut(store._con, "parts/1")
    assert not is_cut(store._con, "pages/1")


def test_an_unknown_group_is_refused(store):
    with pytest.raises(LabelError, match="unknown group 'parts/9'"):
        select(store._con, "parts/9", aim(store))


def test_a_section_that_left_the_index_comes_last(store):
    label = aim(store)
    store.delete_vectors(["d0.md:0"])
    found = select(store._con, "parts/1", label, 1, shown=8)
    assert isinstance(found, Selection)
    gone = Target(locator="file://d0.md", section="d0/part")
    assert gone in found.kept
    assert str(gone) not in [item["target"] for item in found.examples]


def test_an_index_of_another_model_is_refused(store):
    with pytest.raises(LabelError, match="another embedding model"):
        select(store._con, "parts/1", [1.0, 0.0])


@pytest.fixture
def call(tmp_path):
    """A server that may write, with a draft of groups of sections."""
    for number in range(6):
        parts = (
            f"## Fuel\n\nfuel tank pump kerosene {number}",
            f"## Seats\n\nseat row cabin aisle {number}",
        )
        (tmp_path / f"p{number}.md").write_text(f"# P{number}\n\n" + "\n\n".join(parts))
    manifest = tmp_path / ".duckdb-vectors.yaml"
    manifest.write_text("embeddings: hashing\nmcp:\n  write: true\n")
    server = build_server(Settings(manifest=manifest), pages=str(tmp_path))

    def ask(tool, **arguments):
        answer = asyncio.run(server.call_tool(tool, arguments))
        return answer.structured_content or json.loads(answer.content[0].text)

    with VectorStore(settings=Settings(manifest=manifest)) as held:
        index_folder(held, str(tmp_path))
    ask(
        "update_vocabulary",
        changes=[{"add": "concept", "label": "Fuel", "description": "tank and pump"}],
    )
    ask("cluster_documents", kind="facets", groups=2, name="parts")
    ask("cluster_documents", kind="categories", groups=2, name="pages")
    return ask


def labelled(folder):
    return sum(
        side.read_text().count("kb:fuel") for side in folder.glob("*.sidematter.yaml")
    )


@pytest.mark.requirement("170-knowledge-loop", "FR-031")
def test_a_group_of_sections_is_labelled_in_part(call, tmp_path):
    size = call("describe_clusters", name="parts")["groups"][0]["sections"]
    answer = call("assign_labels", label="kb:fuel", group="parts/1")
    kept = -(-size // 4)
    assert answer["left_out"] == size - kept
    assert labelled(tmp_path) == kept
    assert "examples" not in answer
    again = call("assign_labels", label="kb:fuel", group="parts/1")
    assert (again["changed"], again["written"]) == (0, False)


@pytest.mark.requirement("170-knowledge-loop", "FR-031")
def test_removing_takes_the_label_from_the_whole_group(call, tmp_path):
    whole = call("assign_labels", label="kb:fuel", group="parts/1", share=1)
    assert whole["left_out"] == 0
    assert labelled(tmp_path) > 3
    answer = call("assign_labels", label="kb:fuel", group="parts/1", remove=True)
    assert labelled(tmp_path) == 0
    assert "left_out" not in answer


@pytest.mark.requirement("170-knowledge-loop", "FR-032", "FR-021")
def test_the_preview_shows_examples_and_writes_nothing(call, tmp_path):
    answer = call("assign_labels", label="kb:fuel", group="parts/1", dry_run=True)
    assert answer["examples"]
    assert all(set(item) == {"target", "text"} for item in answer["examples"])
    assert labelled(tmp_path) == 0


@pytest.mark.requirement("170-knowledge-loop", "FR-031")
def test_an_excluded_section_is_not_replaced(call, tmp_path):
    dry = call("assign_labels", label="kb:fuel", group="parts/1", dry_run=True)
    out = dry["examples"][0]["target"]
    call("assign_labels", label="kb:fuel", group="parts/1", exclude=[out])
    assert labelled(tmp_path) == len(dry["examples"]) - 1


@pytest.mark.requirement("170-knowledge-loop", "FR-031")
def test_a_group_of_documents_is_labelled_whole(call):
    size = call("describe_clusters", name="pages")["groups"][0]["documents"]
    answer = call("assign_labels", label="kb:fuel", group="pages/1")
    assert answer["changed"] == size
    assert "left_out" not in answer


@pytest.mark.parametrize(
    "arguments",
    [
        {"group": "pages/1"},
        {"targets": ["p0.md"]},
        {"group": "parts/1", "remove": True},
    ],
)
def test_a_share_needs_a_group_of_sections(call, arguments):
    with pytest.raises(ToolError, match="`share` is for giving a label"):
        call("assign_labels", label="kb:fuel", share=0.5, **arguments)
