"""Move a batched command forward by one run.

Batch is a way of working, with no command of its own. Each run of a command
that calls Bedrock fetches the answers of completed jobs, answers what it can
from all earlier answers, submits the requests still missing as new jobs,
reports the jobs still running, and exits with status 3 until nothing is
pending. Then it completes as an online run would. Running the same command
again, by hand or from a scheduler, is the whole procedure.
"""

import json
import sys
from collections.abc import Callable
from typing import Any, TypeVar

from duckdb_vectors.batch import jobs as bedrock_jobs
from duckdb_vectors.batch.queue import BatchQueue, Deferred
from duckdb_vectors.manifest import BatchConfig

T = TypeVar("T")
EXIT_PENDING = 3


def _say(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def sync(queue: BatchQueue, session: Any = None) -> dict:
    """Fetch completed jobs, load their answers and mark the unfinished ones.

    Returns the fetch report. No SDK is imported when no job exists.
    """
    report = bedrock_jobs.fetch(queue.directory, session)
    answers = queue.directory / "answers.jsonl"
    queue.answers.clear()
    if answers.exists():
        for line in answers.read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                queue.answers[record["key"]] = record
    queue.inflight = {
        key
        for job in bedrock_jobs.load_jobs(queue.directory)
        if job["status"] not in bedrock_jobs.FINISHED
        for key in job["keys"]
    }
    return report


def _pass[T](queue: BatchQueue, run: Callable[[BatchQueue], T]) -> T | None:
    queue.reset_run()
    try:
        return run(queue)
    except Deferred:
        return None


def run_batched[T](
    queue: BatchQueue,
    config: BatchConfig,
    run: Callable[[BatchQueue], T],
    session: Any = None,
    say: Callable[[str], None] = _say,
    default_region: str = bedrock_jobs.DEFAULT_REGION,
) -> tuple[T | None, int]:
    """Run ``run(queue)`` as one step of a batched command.

    ``run`` makes its requests through the queue, and either finishes or leaves
    some deferred. Returns ``(result, status)``: the result and 0 when nothing
    is pending, ``(None, 3)`` while jobs are queued or running.
    """
    report = sync(queue, session)
    if report["jobs_fetched"]:
        say(f"fetched {report['answers']} answers of {report['jobs_fetched']} jobs")
    result = _pass(queue, run)
    if not queue.deferred:
        return result, 0
    if queue.fresh:
        waiting = queue.save()
        started = bedrock_jobs.submit(queue, config, session, default_region)
        for job in started:
            say(f"submitted {job['name']}: {job['records']} requests")
            queue.inflight.update(job["keys"])
        if queue.small:
            say(
                f"{queue.small} requests are under the {bedrock_jobs.MIN_RECORDS} "
                "that Bedrock needs for a job: sending them online"
            )
            queue.online = True
            result = _pass(queue, run)
        elif not started:
            say(f"{waiting} requests wait in {queue.directory}")
    running = [
        job
        for job in bedrock_jobs.load_jobs(queue.directory)
        if job["status"] not in bedrock_jobs.FINISHED
    ]
    if not queue.deferred:
        return result, 0
    say(
        f"{len(running)} batch jobs are running or submitted; "
        "run the same command again later"
    )
    return None, EXIT_PENDING
