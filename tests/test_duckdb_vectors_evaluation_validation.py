"""Validation sets (the question commands), with a scripted model."""

import pytest

from development.kb_testing import HASHING
from development.kb_testing import small_validation_set as _validation
from duckdb_vectors.evaluation import support as curation
from duckdb_vectors.evaluation import validation as kb_validation
from duckdb_vectors.locator import local_path


def test_validation_local_drops_copies_and_records_origin(kb, tmp_path):
    validation, chunks, model, cache = _validation(kb, tmp_path)
    report = kb_validation.generate_local(validation, chunks, model, cache, size=4)
    assert report["copied_too_much"] == 4
    assert report["kept"] == len(validation.items) == 4
    for item in validation.items:
        assert item.stratum == "local" and len(item.origin) == 1


def test_validation_contextual_pairs_come_from_different_pages(kb, tmp_path):
    validation, chunks, model, cache = _validation(kb, tmp_path)
    kb_validation.generate_contextual(
        validation, kb, chunks, model, cache, size=3, backend=HASHING
    )
    by_id = {c.chunk_id: c for c in chunks}
    assert validation.items
    for item in validation.items:
        assert item.stratum == "contextual"
        assert local_path(by_id[item.confuser].locator) != item.source


def test_validation_split_is_by_page_and_frozen(kb, tmp_path):
    validation, chunks, model, cache = _validation(kb, tmp_path)
    kb_validation.generate_local(validation, chunks, model, cache, size=8)
    split = kb_validation.freeze_split(validation, dev_share=0.5)
    by_page: dict[str, set] = {}
    for item in validation.items:
        by_page.setdefault(item.source, set()).add(item.split)
    assert all(len(splits) == 1 for splits in by_page.values())
    assert split["dev"] + split["test"] == len(validation.items)
    with pytest.raises(ValueError, match="frozen"):
        kb_validation.freeze_split(validation, dev_share=0.3)
    assert kb_validation.freeze_split(validation, dev_share=0.5) == split


def test_validation_pool_judge_audit_and_kappa(kb, tmp_path):
    validation, chunks, model, cache = _validation(kb, tmp_path)
    kb_validation.generate_local(validation, chunks, model, cache, size=4)
    kb_validation.import_queries(validation, ["refund window", "refund window", ""])
    assert sum(item.stratum == "real" for item in validation.items) == 1
    kb_validation.pool(validation, chunks, [HASHING], ["product: $.product.name"], 5)
    for item in validation.items:
        assert set(item.origin) <= set(item.pooled)
    report = kb_validation.judge(validation, chunks, model, cache, workers=2)
    assert report["judged"] == sum(len(item.pooled) for item in validation.items)
    for item in validation.items:
        assert item.golden == [c for c in item.pooled if item.grades[c] >= 1]
    rows = kb_validation.audit_rows(validation, chunks, size=4)
    assert rows and all(row["human_grade"] == "" for row in rows)
    sheet = tmp_path / "audit.yaml"
    curation.write_sheet(
        sheet,
        kb_validation.audit_sheet(rows),
        kb_validation.AUDIT_HEADER,
        kb_validation.AUDIT_HINTS,
    )
    text = sheet.read_text(encoding="utf-8")
    assert "judge_grade" not in text and "human_grade:  # 0, 1 or 2" in text
    # The person fills the blanks in place; a "no" still counts as rated.
    grades = {(row["item"], row["chunk"]): row["judge_grade"] for row in rows}
    records = curation.read_sheet(sheet)
    for number, record in enumerate(records):
        record["question_valid"] = number > 0  # YAML reads yes / no as booleans
        for passage in record["passages"]:
            passage["human_grade"] = grades[(record["item"], passage["chunk"])]
    graded = kb_validation.sheet_rows(records)
    for row in graded:
        row["judge_grade"] = grades[(row["item"], row["chunk"])]
    result = kb_validation.agreement(graded)
    assert result["rows"] == len(rows) and result["kappa_binary"] == 1.0
    assert result["questions_rated"] == len(records)
    assert result["questions_valid"] == round(1 - 1 / len(records), 3)


def test_a_row_that_the_judge_did_not_grade_is_counted_apart():
    rows = [
        {"item": "a", "chunk": "x", "human_grade": 2, "judge_grade": 2},
        {"item": "a", "chunk": "y", "human_grade": 0, "judge_grade": 0},
        {"item": "a", "chunk": "z", "human_grade": 2, "judge_grade": ""},
    ]
    for row in rows:
        row["question_valid"] = "yes"
    result = kb_validation.agreement(rows)
    assert result["rows"] == 2 and result["unjudged"] == 1
    assert result["kappa_graded"] == 1.0


def test_cohen_kappa():
    assert kb_validation.cohen_kappa([0, 1, 2, 2], [0, 1, 2, 2]) == 1.0
    assert kb_validation.cohen_kappa([0, 0, 1, 1], [0, 1, 0, 1]) == 0.0


def test_the_grade_is_read_from_a_truncated_judge_answer():
    from duckdb_vectors.evaluation.validation import judge_answer

    cut = '```json\n{"grade": 1, "reason": "Le passage mentionne que \'un arbre'
    assert judge_answer(cut) == {"grade": 1, "reason": ""}
    assert judge_answer('{"grade": 2, "reason": "ok"}') == {"grade": 2, "reason": "ok"}
    with pytest.raises(ValueError):
        judge_answer("no grade here")


class _GradeByText:
    """A judge that grades 2 only a passage holding both of its words."""

    usage = None

    def invoke(self, system, blocks, max_tokens):
        import json

        text = "\n".join(block.get("text", "") for block in blocks)
        passage = text.split("Candidate passage", 1)[-1]
        grade = 2 if "claimword" in passage and "noteword" in passage else 0
        return json.dumps({"grade": grade, "reason": ""})


def test_a_footnote_item_is_valid_when_its_call_and_note_answer_it_together(tmp_path):
    from duckdb_vectors.evaluation import validation as v
    from duckdb_vectors.generation import AnswerCache, Model
    from duckdb_vectors.models import Chunk

    call = Chunk(
        chunk_id="p.md:0", text="claimword here[^n]", locator="file://p.md", position=0
    )
    note = Chunk(
        chunk_id="p.md:1", text="[^n]: noteword", locator="file://p.md", position=1
    )
    both = Chunk(
        chunk_id="p.md:2", text="claimword noteword", locator="file://p.md", position=2
    )
    item = v.Item(
        id="footnote-1",
        text="question",
        stratum="footnote",
        origin=[call.chunk_id, note.chunk_id],
        pooled=[call.chunk_id, note.chunk_id, both.chunk_id],
        valid=False,
    )
    validation = v.ValidationSet(corpus="c", items=[item])
    model = Model("fake", engine=_GradeByText())
    v.judge(validation, [call, note, both], model, AnswerCache(tmp_path, model.usage))
    assert item.source_grade == 2
    assert item.valid is True
    assert item.golden == [both.chunk_id]


def test_a_footnote_item_is_judged_with_its_whole_note(tmp_path):
    from duckdb_vectors.evaluation import validation as v
    from duckdb_vectors.generation import AnswerCache, Model
    from duckdb_vectors.models import Chunk

    call = Chunk(
        chunk_id="p.md:0", text="claimword here[^n]", locator="file://p.md", position=0
    )
    cut = Chunk(
        chunk_id="p.md:1", text="[^n]: the start", locator="file://p.md", position=1
    )
    item = v.Item(
        id="footnote-1",
        text="question",
        stratum="footnote",
        origin=[call.chunk_id, cut.chunk_id],
        note="[^n]: the start, then noteword",
        pooled=[call.chunk_id, cut.chunk_id],
        valid=False,
    )
    validation = v.ValidationSet(corpus="c", items=[item])
    model = Model("fake", engine=_GradeByText())
    v.judge(validation, [call, cut], model, AnswerCache(tmp_path, model.usage))
    assert item.source_grade == 2


def test_the_judge_cache_of_another_work_folder_is_copied_without_overwriting(
    tmp_path,
):
    from duckdb_vectors.evaluation import validation as v

    source = tmp_path / "keep" / "cache" / "validation"
    target = tmp_path / "attach" / "cache" / "validation"
    source.mkdir(parents=True)
    target.mkdir(parents=True)
    (source / "a.json").write_text('{"grade": 2}')
    (source / "b.json").write_text('{"grade": 1}')
    (target / "b.json").write_text('{"grade": 0}')
    assert v.copy_cache(tmp_path / "keep", tmp_path / "attach") == 1
    assert (target / "a.json").read_text() == '{"grade": 2}'
    assert (target / "b.json").read_text() == '{"grade": 0}'
    assert v.copy_cache(tmp_path / "none", tmp_path / "attach") == 0


def test_a_question_step_logs_its_prompt_and_keys_its_cache_on_it(kb, tmp_path):
    from duckdb_vectors.generation.prompts import PROMPTS, prompt_for

    entry = PROMPTS["generate-local-questions"]
    validation, chunks, model, cache = _validation(kb, tmp_path)
    kb_validation.generate_local(validation, chunks, model, cache, size=4)
    calls = model.usage.calls
    assert validation.steps[-1]["prompt"] == "query-local.v2"
    reference = prompt_for(entry.key, str(entry.file()))
    kb_validation.generate_local(
        validation, chunks, model, cache, size=4, prompt=reference
    )
    assert model.usage.calls == calls
    assert validation.steps[-1]["prompt"] == "query-local.v2"
    french = prompt_for(entry.key, entry.default().user + "\n\nRéponds en français.")
    kb_validation.generate_local(
        validation, chunks, model, cache, size=4, prompt=french
    )
    assert model.usage.calls == 2 * calls
    assert validation.steps[-1]["prompt"] == f"generate-local-questions@{french.digest}"


def test_the_judge_logs_the_prompt_it_ran(kb, tmp_path):
    from duckdb_vectors.generation.prompts import PROMPTS, prompt_for

    entry = PROMPTS["judge-passage-relevance"]
    validation, chunks, model, cache = _validation(kb, tmp_path)
    kb_validation.generate_local(validation, chunks, model, cache, size=4)
    kb_validation.pool(validation, chunks, [HASHING], [], 5)
    judge = prompt_for(entry.key, entry.default().user + "\n\nSois strict.")
    kb_validation.judge(validation, chunks, model, cache, workers=1, prompt=judge)
    assert validation.steps[-1]["prompt"] == judge.label
    assert judge.label.startswith("judge-passage-relevance@")
