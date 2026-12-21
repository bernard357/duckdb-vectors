---
description: "Package a small agent and its DuckDB index in one container."
---
# Your first agent

A teach-by-example walk-through: package a small agent in a container that
answers questions about [`duckdb-vectors`](https://pypi.org/project/duckdb-vectors/) itself. The agent indexes this very
`documentation/` folder at build time and serves answers from a frozen
index — the canonical build-then-freeze lifecycle.

The runnable assets live in [`src/containerized-agent/`](https://github.com/bernard357/duckdb-vectors/tree/main/src/containerized-agent):
`agent.py`, `requirements.txt`, and a `Dockerfile`.

## What you will build

A container that, given a question about `duckdb-vectors`, returns the most
relevant documentation chunks. The index is built once during
`docker build` and baked into the image; at run time the container only
queries it and answers in tens of milliseconds, with no external service.

```mermaid
flowchart LR
    subgraph build[docker build]
        Docs[documentation/*.md] --> Index[index_folder]
        Index --> DB[(vectors.duckdb)]
    end
    subgraph run[docker run]
        Q[question] --> Store[VectorStore]
        DB --> Store
        Store --> Hits[ranked chunks]
    end
```

## Step 1: write the agent code

The agent is one small module. It has a build-time path that indexes a folder,
and a query-time path that opens the index and retrieves chunks. It
uses the `fastembed` backend (fastembed ONNX) — the minimum viable setup for
real relevance, which runs fully offline once the model is baked into the image.
Switch to `bedrock:titan` for cloud embedding, and pass the retrieved chunks to
an LLM to generate prose answers.

```python
from duckdb_vectors import VectorStore, index_folder

BACKEND = "local:minishlab/potion-multilingual-128M"


def build_index(docs: str, db_path: str) -> None:
    store = VectorStore(db_path=db_path, backend=BACKEND)
    try:
        index_folder(store, docs, recursive=True)
    finally:
        store.close()


def answer(question: str, db_path: str, top_k: int = 5):
    store = VectorStore(db_path=db_path, backend=BACKEND)
    try:
        return store.query(question, top_k=top_k)
    finally:
        store.close()
```

See [`src/containerized-agent/agent.py`](https://github.com/bernard357/duckdb-vectors/blob/main/src/containerized-agent/agent.py) for
the full module with a small CLI.

## Step 2: index the documentation

Point the agent at the documentation folder to build the index:

```shell
$ python src/containerized-agent/agent.py --index ./documentation --database vectors.duckdb
indexed 70 files, 727 chunks (722 embedded)
```

The counts reflect this repository's documentation at the time of writing;
yours will differ as pages are added. The first run downloads the fastembed
model; later runs reuse the cached model.

## Step 3: ask a question locally

```shell
$ python src/containerized-agent/agent.py --database vectors.duckdb "what does Reciprocal Rank Fusion combine?"
  [0.0328] file://introduction-workbook.md — 3. Hybrid search
      A search runs two methods, then merges their results. ...
  [0.0323] file://concepts-workbook.md — Hybrid search
      A search runs two methods, then merges their results. ...
...
```

The top hits are the sections on hybrid search: the retrieval is working. A full agent would feed these chunks to an LLM and return
a written answer; the retrieval step is what `duckdb-vectors` provides.

## Step 4: write the two-stage Dockerfile

The build stage installs the `fastembed` backend, downloads its model, copies the
documentation, and indexes it. The runtime stage copies only the agent, the
frozen index, and the model cache, so the serving image carries no build
tooling and needs no network. The fastembed cache path is pinned so it can be
copied between stages.

```dockerfile
FROM python:3.12-slim AS builder
WORKDIR /build
# OpenCV, used by the PDF chunker's OCR, needs these system libraries.
RUN apt-get update && apt-get install -y --no-install-recommends libxcb1 libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
ENV FASTEMBED_CACHE_PATH=/opt/fastembed_cache
COPY src/containerized-agent/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/containerized-agent/agent.py .
COPY documentation/ ./documentation/
RUN python agent.py --index ./documentation --database /build/vectors.duckdb

FROM python:3.12-slim AS runtime
WORKDIR /app
ENV FASTEMBED_CACHE_PATH=/opt/fastembed_cache
COPY src/containerized-agent/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/containerized-agent/agent.py .
COPY --from=builder /build/vectors.duckdb /app/vectors.duckdb
COPY --from=builder /opt/fastembed_cache /opt/fastembed_cache
ENV DUCKDB_VECTORS_DATABASE=/app/vectors.duckdb
ENTRYPOINT ["python", "agent.py", "--database", "/app/vectors.duckdb"]
CMD ["what is duckdb-vectors?"]
```

See [`src/containerized-agent/Dockerfile`](https://github.com/bernard357/duckdb-vectors/blob/main/src/containerized-agent/Dockerfile).

## Step 5: build and run the container

Build from the repository root (the build context must include both
`src/containerized-agent/` and `documentation/`):

```shell
$ docker build -f src/containerized-agent/Dockerfile -t duckdb-vectors-agent .
$ docker run --rm duckdb-vectors-agent "what does Reciprocal Rank Fusion combine?"
```

The frozen index is inside the image, so the container needs no volume and no
network to answer.

## Next steps

- [AWS Lambda guide](aws-lambda-guide): ship the agent as a function.
- [Agent sandbox on Kubernetes guide](agent-sandbox-kubernetes-guide): run it in an isolated pod.
- [Connect to your agent or editor](connect-guide): the SDK and MCP routes.
