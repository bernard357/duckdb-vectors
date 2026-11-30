"""A stand-in for the AWS clients that Bedrock batch jobs use.

One :class:`FakeAws` is the boto3 session: it hands out a ``bedrock`` client (jobs),
an ``s3`` client (input and output files) and a ``bedrock-runtime`` client
(online calls). A job stays ``InProgress`` until the test sets ``status``; when
the output is read, each input record gets an answer built by ``answer``.
"""

import io
import json
from collections.abc import Callable
from typing import Any

from development.kb_testing import fake_invoke


def titan_vector(text: str, dimensions: int = 1024) -> list[float]:
    """A deterministic vector for ``text``, the size of a Titan embedding."""
    seed = sum(ord(char) for char in text) % 97 + 1
    return [((index * seed) % 13) / 13 for index in range(dimensions)]


class FakeAws:
    """The session, the clients and the jobs of a fake AWS account."""

    def __init__(self) -> None:
        self.status = "InProgress"
        self.jobs: list[dict[str, Any]] = []
        self.objects: dict[str, bytes] = {}
        self.online_calls = 0
        self.regions: set[str | None] = set()
        self.answer: Callable[[dict], dict] = self._answer

    @staticmethod
    def _answer(model_input: dict) -> dict:
        if "inputText" in model_input:
            return {"embedding": titan_vector(model_input["inputText"])}
        texts = [part["text"] for part in model_input["messages"][0]["content"]]
        text = fake_invoke(model_input["system"], [{"text": t} for t in texts], 300)
        return {
            "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": 10, "output_tokens": 2},
        }

    def Session(self, *args: Any, **kwargs: Any) -> "FakeAws":  # noqa: N802
        """Behave as ``boto3.Session``."""
        return self

    def client(self, name: str, region_name: str | None = None, **kwargs: Any) -> Any:
        """Return the fake client of ``name``."""
        self.regions.add(region_name)
        return {
            "bedrock": _Bedrock,
            "s3": _S3,
            "bedrock-runtime": _Runtime,
        }[name](self)


class _Bedrock:
    def __init__(self, aws: FakeAws) -> None:
        self.aws = aws

    def create_model_invocation_job(self, **kwargs: Any) -> dict:
        uri = kwargs["inputDataConfig"]["s3InputDataConfig"]["s3Uri"]
        self.aws.jobs.append({**kwargs, "input": uri})
        return {"jobArn": f"arn:aws:bedrock:job/{len(self.aws.jobs)}"}

    def get_model_invocation_job(self, jobIdentifier: str) -> dict:  # noqa: N803
        return {"status": self.aws.status, "message": ""}


class _S3:
    def __init__(self, aws: FakeAws) -> None:
        self.aws = aws

    def put_object(self, Bucket: str, Key: str, Body: bytes) -> None:  # noqa: N803
        self.aws.objects[f"{Bucket}/{Key}"] = Body

    def list_objects_v2(self, Bucket: str, Prefix: str) -> dict:  # noqa: N803
        keys = [k for k in self.aws.objects if k.startswith(f"{Bucket}/{Prefix}")]
        if not keys:
            prefix = Prefix.rsplit("/output/", 1)[0]
            source = f"{Bucket}/{prefix}/input.jsonl"
            rows = []
            for line in self.aws.objects[source].decode().splitlines():
                record = json.loads(line)
                rows.append(
                    json.dumps(
                        {
                            "recordId": record["recordId"],
                            "modelOutput": self.aws.answer(record["modelInput"]),
                        }
                    )
                )
            out = f"{Bucket}/{Prefix}input.jsonl.out"
            self.aws.objects[out] = ("\n".join(rows) + "\n").encode()
            keys = [out]
        return {"Contents": [{"Key": k.split("/", 1)[1]} for k in keys]}

    def get_object(self, Bucket: str, Key: str) -> dict:  # noqa: N803
        return {"Body": io.BytesIO(self.aws.objects[f"{Bucket}/{Key}"])}


class _Runtime:
    def __init__(self, aws: FakeAws) -> None:
        self.aws = aws

    def invoke_model(self, modelId: str, body: str) -> dict:  # noqa: N803
        self.aws.online_calls += 1
        text = json.loads(body)["inputText"]
        payload = json.dumps({"embedding": titan_vector(text)}).encode()
        return {"body": io.BytesIO(payload)}

    def converse(self, **kwargs: Any) -> dict:
        self.aws.online_calls += 1
        blocks = kwargs["messages"][0]["content"]
        text = fake_invoke(kwargs["system"][0]["text"], blocks, 300)
        return {
            "output": {"message": {"content": [{"text": text}]}},
            "usage": {"inputTokens": 5, "outputTokens": 1},
        }
