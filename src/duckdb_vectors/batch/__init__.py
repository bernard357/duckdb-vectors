"""Bedrock batch jobs, shared by embeddings and generation.

``queue`` holds the requests and the answers, ``jobs`` talks to Bedrock and S3,
``embeddings`` batches the vectors of ``index``, and ``runner`` moves a command
forward by one run.
"""

from duckdb_vectors.batch.queue import BatchQueue, Deferred
from duckdb_vectors.batch.runner import EXIT_PENDING, run_batched

__all__ = ["EXIT_PENDING", "BatchQueue", "Deferred", "run_batched"]
