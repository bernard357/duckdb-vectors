"""Bedrock batch jobs: submit the queued requests, follow the jobs, fetch answers.

Batch inference has its own quotas, well above the daily token quota of
on-demand calls, and costs half as much, at the price of a delay (Bedrock aims
to finish a job within 24 hours). A job takes one model, so requests are grouped
by kind, model and region. The bucket must be in the region of the job, and the
role must let ``bedrock.amazonaws.com`` read and write it and invoke the model.
"""

import datetime
import json
from pathlib import Path
from typing import Any

from duckdb_vectors.batch.queue import BatchQueue
from duckdb_vectors.manifest import BatchConfig

MIN_RECORDS = 100  # Bedrock refuses smaller batch jobs
MAX_RECORDS = 50_000
MAX_BYTES = 900_000_000  # under the 1 GB input file limit
ANTHROPIC_VERSION = "bedrock-2023-05-31"
FINISHED = ("Completed", "Failed", "Stopped", "Expired", "PartiallyCompleted")
DEFAULT_REGION = "eu-central-1"


def record(request: dict) -> dict:
    """A batch record for ``request``: Anthropic Messages or a Titan embedding."""
    if request.get("kind") == "embedding":
        return {
            "recordId": request["key"],
            "modelInput": {"inputText": request["text"]},
        }
    return {
        "recordId": request["key"],
        "modelInput": {
            "anthropic_version": ANTHROPIC_VERSION,
            "max_tokens": request["max_tokens"],
            "temperature": 0,
            "system": request["system"],
            "messages": [
                {
                    "role": "user",
                    "content": [{"type": "text", "text": t} for t in request["texts"]],
                }
            ],
        },
    }


def split_jobs(lines: list[str]) -> list[list[str]]:
    """Group records into jobs under the record and size limits."""
    jobs: list[list[str]] = [[]]
    size = 0
    for line in lines:
        if jobs[-1] and (len(jobs[-1]) >= MAX_RECORDS or size + len(line) > MAX_BYTES):
            jobs.append([])
            size = 0
        jobs[-1].append(line)
        size += len(line.encode()) + 1
    return [job for job in jobs if job]


def parse_output(text: str) -> tuple[list[dict], list[dict]]:
    """``(answers, errors)`` from a batch output file.

    An answer holds ``text`` for a generation and ``embedding`` for an embedding.
    """
    answers, errors = [], []
    for line in text.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        output = row.get("modelOutput") or {}
        content = output.get("content") or []
        if row.get("error") or not (content or output.get("embedding")):
            errors.append({"key": row.get("recordId"), "error": row.get("error")})
            continue
        answer: dict[str, Any] = {"key": row["recordId"]}
        if output.get("embedding"):
            answer["embedding"] = output["embedding"]
        else:
            answer["text"] = content[0].get("text", "").strip()
            answer["usage"] = output.get("usage", {})
        answers.append(answer)
    return answers, errors


def jobs_file(directory: Path) -> Path:
    """Where the jobs of a queue directory are recorded."""
    return directory / "jobs.json"


def load_jobs(directory: Path) -> list[dict]:
    """The jobs recorded in a queue directory."""
    path = jobs_file(directory)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def save_jobs(directory: Path, jobs: list[dict]) -> None:
    """Record the jobs of a queue directory."""
    jobs_file(directory).write_text(json.dumps(jobs, indent=1), encoding="utf-8")


def _session(session: Any) -> Any:
    if session is not None:
        return session
    import boto3

    return boto3.Session()


def refresh(directory: Path, session: Any = None) -> list[dict]:
    """Update and return the status of every unfinished job."""
    jobs = load_jobs(directory)
    session = _session(session) if jobs else None
    for job in jobs:
        if job["status"] in FINISHED:
            continue
        bedrock = session.client("bedrock", region_name=job["region"])
        detail = bedrock.get_model_invocation_job(jobIdentifier=job["arn"])
        job["status"] = detail["status"]
        job["message"] = detail.get("message", "")
    save_jobs(directory, jobs)
    return jobs


def fetch(directory: Path, session: Any = None) -> dict:
    """Download the answers of completed jobs into ``answers.jsonl``.

    Returns a report with the jobs fetched, the answers, the errors and the
    tokens that generation jobs used.
    """
    jobs = refresh(directory, session)
    report: dict[str, Any] = {"jobs_fetched": 0, "answers": 0, "errors": 0, "usage": {}}
    pending = [
        job
        for job in jobs
        if not job["fetched"] and job["status"] in ("Completed", "PartiallyCompleted")
    ]
    if not pending:
        return report
    session = _session(session)
    answers_file = directory / "answers.jsonl"
    for job in pending:
        s3 = session.client("s3", region_name=job["region"])
        listing = s3.list_objects_v2(
            Bucket=job["bucket"], Prefix=f"{job['prefix']}/output/"
        )
        for item in listing.get("Contents", []):
            if not item["Key"].endswith(".jsonl.out"):
                continue
            body = s3.get_object(Bucket=job["bucket"], Key=item["Key"])["Body"].read()
            answers, errors = parse_output(body.decode("utf-8"))
            with answers_file.open("a", encoding="utf-8") as handle:
                for answer in answers:
                    usage = answer.pop("usage", {})
                    handle.write(json.dumps(answer, ensure_ascii=False) + "\n")
                    for name, value in usage.items():
                        if isinstance(value, int):
                            report["usage"][name] = report["usage"].get(name, 0) + value
            report["answers"] += len(answers)
            report["errors"] += len(errors)
        job["fetched"] = True
        report["jobs_fetched"] += 1
    save_jobs(directory, jobs)
    return report


def submit(
    queue: BatchQueue,
    config: BatchConfig,
    session: Any = None,
    default_region: str = DEFAULT_REGION,
) -> list[dict]:
    """Start jobs for the queued requests that no job holds yet.

    Requests are grouped by kind, model and region, one or more jobs each.
    A group with fewer than :data:`MIN_RECORDS` requests is left out, since
    Bedrock refuses it; ``queue.small`` counts those requests, for the caller to
    send online. Raises ``ValueError`` when the bucket or the role is missing.
    """
    if not config.bedrock_bucket or not config.bedrock_role_arn:
        raise ValueError(
            "batch needs bedrock_bucket and bedrock_role_arn in the batch section"
        )
    directory = queue.directory
    session = _session(session)
    jobs = load_jobs(directory)
    held = {k for job in jobs if job["status"] != "Failed" for k in job["keys"]}
    groups: dict[tuple[str, str, str], list[dict]] = {}
    for request in queue.pending.values():
        if request["key"] in held or request["key"] in queue.answers:
            continue
        group = (
            request.get("kind", "generation"),
            request["model_id"],
            request.get("region") or default_region,
        )
        groups.setdefault(group, []).append(request)
    started: list[dict] = []
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%d-%H%M%S")
    for (kind, model_id, region), requests in groups.items():
        if len(requests) < MIN_RECORDS:
            queue.small += len(requests)
            continue
        s3 = session.client("s3", region_name=region)
        bedrock = session.client("bedrock", region_name=region)
        lines = [json.dumps(record(r), ensure_ascii=False) for r in requests]
        for _number, chunk in enumerate(split_jobs(lines)):
            name = f"dv-{kind[:3]}-{stamp}-{len(jobs) + len(started)}"[:63]
            prefix = f"{directory.parent.name}/{name}"
            bucket = config.bedrock_bucket
            s3.put_object(
                Bucket=bucket,
                Key=f"{prefix}/input.jsonl",
                Body=("\n".join(chunk) + "\n").encode("utf-8"),
            )
            response = bedrock.create_model_invocation_job(
                jobName=name,
                roleArn=config.bedrock_role_arn,
                modelId=model_id,
                inputDataConfig={
                    "s3InputDataConfig": {
                        "s3Uri": f"s3://{bucket}/{prefix}/input.jsonl"
                    }
                },
                outputDataConfig={
                    "s3OutputDataConfig": {"s3Uri": f"s3://{bucket}/{prefix}/output/"}
                },
            )
            started.append(
                {
                    "name": name,
                    "arn": response["jobArn"],
                    "bucket": bucket,
                    "prefix": prefix,
                    "kind": kind,
                    "model_id": model_id,
                    "region": region,
                    "records": len(chunk),
                    "keys": [json.loads(line)["recordId"] for line in chunk],
                    "status": "Submitted",
                    "fetched": False,
                }
            )
    save_jobs(directory, jobs + started)
    return started
