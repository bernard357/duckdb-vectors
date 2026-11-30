"""Bedrock batch jobs, driven by ``index``, ``annotate`` and ``judge-passages``."""

import json

import pytest
from typer.testing import CliRunner

from development.fake_bedrock import FakeAws
from development.kb_testing import fake_invoke
from duckdb_vectors.annotation import annotate as kb_context
from duckdb_vectors.batch import jobs as batch_jobs
from duckdb_vectors.batch.queue import BatchQueue, request_key
from duckdb_vectors.cli import app
from duckdb_vectors.generation import AnswerCache, Model

runner = CliRunner()
BATCH = "batch:\n  bedrock_bucket: bucket\n  bedrock_role_arn: arn:aws:iam::1:role/r\n"


@pytest.fixture
def aws(monkeypatch):
    fake = FakeAws()
    import boto3

    monkeypatch.setattr(boto3, "Session", fake.Session)
    monkeypatch.setattr(boto3, "client", fake.client)
    return fake


def make_pages(folder, count, sections=1):
    folder.mkdir(parents=True, exist_ok=True)
    for number in range(count):
        body = "".join(
            f"## Part {part}\n\nPage {number} part {part} says unique{number}x{part} "
            f"words about topic{number}.\n\n"
            for part in range(sections)
        )
        (folder / f"page-{number}.md").write_text(f"# Page {number}\n\n{body}")


def run(folder, *args):
    return runner.invoke(app, ["--manifest", str(folder), *args])


def manifest(folder, text):
    (folder / ".duckdb-vectors.yaml").write_text(text)


def test_batch_mode_queues_then_completes_from_fetched_answers(kb, tmp_path):
    queue = BatchQueue(tmp_path / "batch")
    model = Model("fake", batch=queue)
    cache = AnswerCache(tmp_path / "cache", model.usage)
    contexts = kb_context.contextualize_folder(kb, model, cache, workers=2)
    assert all(not page for page in contexts.values())  # nothing answered yet
    waiting = queue.save()
    assert waiting == queue.deferred > 0
    pending = [
        json.loads(line)
        for line in (tmp_path / "batch" / "pending.jsonl").read_text().splitlines()
    ]
    rows = []
    for request in pending:
        batch_record = batch_jobs.record(request)
        assert batch_record["modelInput"]["messages"][0]["role"] == "user"
        text = fake_invoke(
            request["system"], [{"text": t} for t in request["texts"]], 300
        )
        rows.append(
            json.dumps(
                {
                    "recordId": request["key"],
                    "modelOutput": {
                        "content": [{"type": "text", "text": text}],
                        "usage": {"input_tokens": 10, "output_tokens": 2},
                    },
                }
            )
        )
    rows.append(json.dumps({"recordId": "x", "error": {"errorMessage": "boom"}}))
    answers, errors = batch_jobs.parse_output("\n".join(rows))
    assert len(answers) == waiting and len(errors) == 1
    with (tmp_path / "batch" / "answers.jsonl").open("w") as handle:
        for answer in answers:
            handle.write(json.dumps({"key": answer["key"], "text": answer["text"]}))
            handle.write("\n")
    replay = Model("fake", batch=BatchQueue(tmp_path / "batch"))
    done = kb_context.contextualize_folder(kb, replay, cache, workers=2)
    assert replay.batch.deferred == 0
    assert all(page for page in done.values())
    assert request_key("m", "s", [{"text": "a"}, {"cachePoint": {}}], 5) == (
        request_key("m", "s", [{"text": "a"}], 5)
    )


def test_batch_jobs_respect_the_record_limit(monkeypatch):
    monkeypatch.setattr(batch_jobs, "MAX_RECORDS", 3)
    assert [len(job) for job in batch_jobs.split_jobs(["{}"] * 7)] == [3, 3, 1]


def test_embedding_records_and_outputs_round_trip():
    request = {"key": "k", "kind": "embedding", "text": "hello"}
    assert batch_jobs.record(request)["modelInput"] == {"inputText": "hello"}
    answers, errors = batch_jobs.parse_output(
        json.dumps({"recordId": "k", "modelOutput": {"embedding": [0.5, 0.25]}})
    )
    assert answers == [{"key": "k", "embedding": [0.5, 0.25]}] and not errors


def test_index_batches_bedrock_embeddings_across_runs(tmp_path, aws):
    folder = tmp_path / "kb"
    make_pages(folder, 120)
    manifest(folder, "embeddings: bedrock:titan\n" + BATCH)
    first = run(folder, "index")
    assert first.exit_code == 3, first.output
    assert len(aws.jobs) == 1 and "submitted" in first.output
    again = run(folder, "index")  # the job is still running
    assert again.exit_code == 3 and len(aws.jobs) == 1
    aws.status = "Completed"
    done = run(folder, "index")
    assert done.exit_code == 0, done.output
    assert json.loads(done.stdout)["chunks"] == 120
    assert len(aws.jobs) == 1 and aws.online_calls == 0
    listed = json.loads(run(folder, "status").stdout)
    assert listed["batch"][0]["status"] == "Completed"
    assert listed["batch"][0]["kind"] == "embedding"
    final = json.loads(run(folder, "index").stdout)
    assert final["embedded"] == 0 and final["written"] == 0


def test_annotate_batches_a_bedrock_model_across_runs(tmp_path, aws):
    folder = tmp_path / "kb"
    make_pages(folder, 60, sections=2)
    manifest(
        folder,
        "embeddings: local:hashing\nannotation:\n  model: bedrock:eu.model\n" + BATCH,
    )
    assert run(folder, "annotate", "--check").exit_code == 1
    first = run(folder, "annotate")
    assert first.exit_code == 3, first.output
    assert len(aws.jobs) == 1 and aws.jobs[0]["modelId"] == "eu.model"
    assert not list(folder.glob("*.sidematter.yaml"))  # nothing written yet
    assert run(folder, "annotate").exit_code == 3 and len(aws.jobs) == 1
    aws.status = "Completed"
    done = run(folder, "annotate")
    assert done.exit_code == 0, done.output
    assert json.loads(done.stdout)["pages_changed"] == 60
    assert run(folder, "annotate", "--check").exit_code == 0
    assert aws.online_calls == 0


def test_under_a_hundred_requests_go_online_and_say_so(tmp_path, aws):
    folder = tmp_path / "kb"
    make_pages(folder, 5)
    manifest(folder, "embeddings: bedrock:titan\n" + BATCH)
    result = run(folder, "index")
    assert result.exit_code == 0, result.output
    assert "under the 100" in result.output
    assert aws.jobs == [] and aws.online_calls == 5


def test_no_batch_goes_online(tmp_path, aws):
    folder = tmp_path / "kb"
    make_pages(folder, 120)
    manifest(folder, "embeddings: bedrock:titan\n" + BATCH)
    result = run(folder, "index", "--no-batch")
    assert result.exit_code == 0, result.output
    assert aws.jobs == [] and aws.online_calls == 120


def test_a_job_takes_the_region_of_the_model(tmp_path, aws):
    folder = tmp_path / "kb"
    make_pages(folder, 120)
    manifest(
        folder,
        "embeddings:\n  model: bedrock:titan\n  bedrock_region: eu-west-3\n" + BATCH,
    )
    assert run(folder, "index").exit_code == 3
    assert aws.jobs and "eu-west-3" in aws.regions


def test_batch_without_bucket_and_role_is_a_usage_error(tmp_path, aws):
    folder = tmp_path / "kb"
    make_pages(folder, 120)
    manifest(folder, "embeddings: bedrock:titan\nbatch:\n  bedrock_bucket: b\n")
    result = run(folder, "index")
    assert result.exit_code == 2 and "bedrock_role_arn" in result.output
