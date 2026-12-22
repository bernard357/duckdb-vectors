---
description: "Run duckdb-vectors search inside an AWS Lambda function with the index baked into the image."
level: advanced
time: 45 minutes
path: SDK
---

# AWS Lambda

A teach-by-example walk-through for the simplest useful shape: a Lambda
function that takes a question as input and returns a grounded answer as
output. No agentic loop — one retrieval, one Bedrock call, one response. This
is RAG reduced to a stateless function.

## When should I use Lambda instead of AgentCore?

Use Lambda when the interaction is a single turn: one question, one retrieval,
one model call, one answer — no multi-step tool use, no session memory. It is
the cheapest, simplest shape and scales to zero. Reach for
[AgentCore](aws-bedrock-agentcore-guide.md) when you need the agentic loop:
multi-turn sessions, tool orchestration, and managed memory.

## Understand the Lambda pattern

[AWS Lambda](https://docs.aws.amazon.com/lambda/latest/dg/welcome.html) runs a
function in response to an event and scales to zero when idle. For
[`duckdb-vectors`](https://pypi.org/project/duckdb-vectors/) this is the simplest useful shape: a stateless function that
takes a question, retrieves grounding chunks from a baked-in index, makes one
direct Bedrock call to generate an answer, and returns it — no agentic loop, no
session. The index ships inside the function's container image and is opened
read-only. This workbook answers the practical questions of packaging and
operating that function.

## What you will build

A container-image Lambda whose `/invoke` takes `{"question": "..."}` and
returns `{"answer": "..."}`. The documentation index is baked into the image;
the handler retrieves chunks with `duckdb-vectors` and asks a Bedrock model to
answer from them.

```mermaid
flowchart LR
    Event["{question}"] --> Handler[Lambda handler]
    DB[(vectors.duckdb in image)] --> Store[VectorStore]
    Handler --> Store
    Store --> Context[top-k chunks]
    Context --> Bedrock[bedrock InvokeModel]
    Bedrock --> Response["{answer}"]
```

## Step 1: bake the index into the image

Lambda container images are read-only except for `/tmp`. Bake the index at
build time: the store opens a file that it cannot write read-only, so no
writable path is needed. This was tested with a read-only file in a read-only
folder, not on a deployed Lambda function:

```dockerfile
FROM public.ecr.aws/lambda/python:3.12
RUN pip install duckdb-vectors
COPY documentation/ ${LAMBDA_TASK_ROOT}/documentation/
RUN duckdb-vectors index ${LAMBDA_TASK_ROOT}/documentation \
    --database ${LAMBDA_TASK_ROOT}/vectors.duckdb --embeddings local:minishlab/potion-multilingual-128M
COPY handler.py ${LAMBDA_TASK_ROOT}/
CMD ["handler.lambda_handler"]
```

## Step 2: write the handler

Open the store once at module load (reused across warm invocations), retrieve
per request, and make a single direct Bedrock call to generate the answer:

```python
import json

import boto3

from duckdb_vectors import VectorStore

store = VectorStore(
    db_path="vectors.duckdb", backend="local:minishlab/potion-multilingual-128M"
)
bedrock = boto3.client("bedrock-runtime")
MODEL_ID = "anthropic.claude-3-5-sonnet-20240620-v1:0"


def lambda_handler(event, context):
    question = event.get("question", "")
    hits = store.query(question, top_k=5)
    grounding = "\n\n".join(f"[{h.chunk.locator}] {h.chunk.text}" for h in hits)

    body = {
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 512,
        "messages": [
            {
                "role": "user",
                "content": (
                    f"Answer using only this context:\n\n{grounding}\n\n"
                    f"Question: {question}"
                ),
            }
        ],
    }
    response = bedrock.invoke_model(modelId=MODEL_ID, body=json.dumps(body))
    payload = json.loads(response["body"].read())
    answer = payload["content"][0]["text"]
    return {"answer": answer, "sources": [h.chunk.locator for h in hits]}
```

The store is created at module scope so the index is opened once per execution
environment and reused across warm invocations. Trigger a warm-up query if you
use the `fastembed` backend, so the first real request does not pay the
one-time model load.

## Step 3: package and deploy

Build the image, push to ECR, and create the function from it:

```shell
$ docker build -t duckdb-vectors-lambda .
$ aws ecr create-repository --repository-name duckdb-vectors-lambda
$ # docker tag + push to the ECR repository URI, then:
$ aws lambda create-function \
    --function-name duckdb-vectors-rag \
    --package-type Image \
    --code ImageUri=<account>.dkr.ecr.<region>.amazonaws.com/duckdb-vectors-lambda:latest \
    --role arn:aws:iam::<account>:role/<lambda-execution-role> \
    --timeout 30 --memory-size 2048
```

## What permissions are required?

`duckdb-vectors` reads a local file and needs no AWS permissions. The function's execution role needs `bedrock:InvokeModel` on the answer model (and on the Titan embed model if you use it). Credentials come from the execution context via the default boto3 chain — the same inherit-from-the-role model used on AgentCore, ECS, and EC2.

## How do I keep cold starts low?

- Open the `VectorStore` at module scope so it is created once per execution
  environment and reused across warm invocations.
- Keep `memory-size` at 2,048 MB or more with the default model: a search needs
  [about 1.4 GB](production-workbook#how-much-memory-and-disk-does-it-need), and a
  container limited to 1 GB was killed. More memory also means more CPU, which
  speeds both the model load and the scan.

## What about image size?

The base install now bundles PDF ingestion and local OCR — `pypdf`,
`pypdfium2` (which ships its own PDFium binary), and `rapidocr-onnxruntime`
(which pulls OpenCV; its ONNX runtime is shared with `fastembed`). That grows
the image, so keep it lean:

- Build the index in a builder stage and copy only `vectors.duckdb` into the
  runtime stage, so build-only tooling never reaches the final image.
- Start from a slim base image and prune caches (`pip` wheels, `apt` lists)
  after install.
- Drop unused locales and any OCR models you do not need; bake only the models
  your documents actually require.

## Next steps

- [AWS Bedrock AgentCore guide](aws-bedrock-agentcore-guide): run the same agent as a managed runtime.
- [Your first agent](containerized-agent-guide): the container route.
- [Configuration reference](configuration-reference): the environment variables the function reads.
