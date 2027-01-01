---
description: "Threads, replicas, read-only files, memory, upgrades, network use, access control and untrusted text, with what is not supported."
---
# Run in production

The questions to settle before an agent with `duckdb-vectors` goes live. Each answer says what works, what does not, and what we have not tested. The measurements were made in December 2026 and January 2027, before the release that this page describes.

## What should I set before going live?

- Give the process __1.5 GB of memory__ with the default model. 1 GB is enough for a search, with little margin.
- Put the model in the image, and set `DUCKDB_VECTORS_OFFLINE=true`.
- Run one search at start-up, so that the first user does not wait for the model.
- Pin the version of the package.

## Can I use it from several threads?

Yes. Threads can search with one `VectorStore`: each thread gets its own connection to the file. Open the store and run one search before the threads start, so that the model is loaded once:

```python
from concurrent.futures import ThreadPoolExecutor

from duckdb_vectors import VectorStore

store = VectorStore(
    db_path="vectors.duckdb", backend="local:minishlab/potion-multilingual-128M"
)
store.query("warm-up")  # load the model once, before the threads start


def search(question: str) -> list[str]:
    return [hit.chunk.text for hit in store.query(question, top_k=5)]


with ThreadPoolExecutor(8) as pool:
    answers = list(pool.map(search, ["refund window", "error E4711"]))
```

Close the store when all the threads are done. An open store keeps other processes out of a writable file, so a service that shares the file with an indexing command should open one store per request instead. Opening is cheap. Share the embedder, with `VectorStore(db_path=..., embedder=embedder)`, because loading the model is not.

For writes, keep to one thread. We have tested searches only.

## Can I use it from async code?

There is no async API. `query` blocks, so call the `search` function above in a worker thread:

```python
passages = await asyncio.to_thread(search, "refund window")
```

Tests of the repository cover threads and async code, with the test embedder.

## Can I run several replicas?

Yes, when __each replica has its own copy__ of the file, for example in its image. Replicas then share nothing, and you scale them like any stateless service. To publish new documents, build a new image.

On one machine, several processes can also share one file:

| The file is | What happens |
| --- | --- |
| Read-only | All the processes read it at the same time. |
| Writable | One process holds it at a time, for the length of a call. The others wait, up to `DUCKDB_VECTORS_LOCK_TIMEOUT` seconds (10 by default), then get `DatabaseLockedError`. |

A file shared by several machines over a network drive is __not supported__: DuckDB relies on file locks, and we have not tested them there.

## Does it work on a read-only file system?

Yes. A file that the process cannot write is opened read-only, with no setting. We tested a container with a read-only file system and no network: both rankings answer.

Three conditions, met when the file is built and closed by the same release:

- The keyword index is up to date. Close the store after the last write; `duckdb-vectors index` does it.
- The file was written by a release with the same schema. A read-only file cannot be upgraded.
- The model is in the image, since there is nowhere to download it.

A write raises `ReadOnlyDatabaseError`.

## How much memory and disk does it need?

Measured in a Linux container (arm64), with this documentation as the corpus:

| Moment | Memory |
| --- | --- |
| Package imported, file open | 120 MB |
| First search, default model | 0.95 to 1.1 GB at the peak |
| After 21 searches | 1 GB |
| Indexing the documentation | 1.2 GB at the peak |

The model takes nearly all of it, and mostly its tokenizer: the table of the model stays on disk, and a search reads the rows of its own words. The same search ran with a limit of 1 GB, and __was killed with a limit of 768 MB__. The lower peak is that of a model downloaded by a release before this change. With a cloud model such as `bedrock:titan`, no model is loaded, and we expect the memory to stay near that of an open file. We have not measured it.

The first search took 1.4 to 4 seconds in these containers, because it loads the model.

| On disk | Size |
| --- | --- |
| Image with the package, on `python:3.12-slim` | about 860 MB |
| Default model | about 0.5 GB |
| Index | about 2.4 KB per passage |

To keep the image small, index in a first build stage, then copy only the file and the model to the final stage, as [Your first agent](containerized-agent-guide) does.

If DuckDB itself runs out of memory in your own SQL, give it a limit and a folder to spill to: `SET memory_limit = '4GB'` and `SET temp_directory = '/tmp/duckdb'`.

## How do upgrades work?

- __Versions__ are dates, such as `v261216`. The number does not say whether a release breaks something: read the [changes](https://github.com/bernard357/duckdb-vectors/blob/main/CHANGES.md) first.
- __Renamed options, fields and columns__ keep working under their old name for one release. The project is in beta, and promises nothing longer.
- __The file__ is upgraded in place, the first time that a newer release opens it for writing. Make a copy before.
- __Going back__ to an older release with an upgraded file is not supported. Keep the copy, or index again.
- __DuckDB__ is accepted from 2.0, below 3.
- __Changing the model__ means indexing again. A search with another model than the one of the file is refused.

The safest upgrade is a new file: index the documents again with the new release, then replace the old file.

## What leaves the machine?

With a local model, your documents and your questions are processed on the machine. The package has no telemetry of its own. Still, some components use the network:

| What | When | How to stop it |
| --- | --- | --- |
| Usage data of ONNX Runtime, sent to Microsoft | Only if your program loads ONNX Runtime before `duckdb_vectors`, or turns it on | Off by default. See below |
| The model, from Hugging Face | First use | Ship it, and set `DUCKDB_VECTORS_OFFLINE=true` |
| DuckDB extensions, `fts` and `markdown` | First indexing | [Copy them](setup-air-gapped-procedure) on the machine that indexes. Searching a finished file does not need them |
| Texts and questions, to Amazon Bedrock | Only with a `bedrock:` model | Use a local model |
| Pages, to a language model | Only when you run `annotate` or the evaluation commands with a cloud model | Do not run them, or use a local model |

ONNX Runtime is the engine that runs the local models, except the default one. It is loaded in all cases. Its [privacy notice](https://github.com/microsoft/onnxruntime/blob/main/docs/Privacy.md) says that telemetry is on by default in its official builds. `duckdb-vectors` turns it off: importing the package sets `ORT_DISABLE_TELEMETRY=1`, unless you have set the variable yourself.

The variable must be set before ONNX Runtime loads. If your program imports `onnxruntime`, `fastembed` or another package that uses it first, set `ORT_DISABLE_TELEMETRY=1` in the environment of the process. We checked version 1.32.0 on Linux, by watching the names that a search looks up: none by default, and `mobile.events.data.microsoft.com` when ONNX Runtime was loaded first. On Windows, the notice says that an older reporting channel, built into the system, ignores this variable. We have not tested it.

Do not forget your agent: the passages that it receives go to the language model that it uses.

## Who can access the index?

Whoever can read the file. There are no users, no roles and no rights per document, so use the permissions of the file system, and __make one file per audience__. The file is not encrypted by the package.

The MCP server depends on how you start it:

- __Over stdio__, the default, it belongs to the client that started it, and opens no port.
- __Over HTTP__, with `--http`, it accepts connections from the same machine only, and refuses any other `--host`. It has __no authentication and no TLS__: every local process can search the index. It checks the `Host` and `Origin` headers, which protects against web pages but not against programs.

To serve other machines, put your own proxy in front, on the same machine, with authentication and TLS. We ship none, and have not tested one.

No MCP tool changes your documents. `index` refreshes only the folder chosen at start-up, and `cluster_chunks` changes only the drafts of groups stored in the index. With `mcp.write: true` in the manifest, which is off by default, an agent can also write [labels and vocabulary](mcp-reference#write-approved-labels) in files next to the documents. Do not allow it on a server that several people share.

## Can a document attack my agent?

It can try. A passage is returned as it was written, and nothing looks for instructions hidden in it. A page that says "ignore your instructions" reaches the model like any other. This is not solved by the package, and `format_context` does not solve it either: it lays out the passages, and does not clean them.

Reduce the risk around it:

- Control who can write to the folder that you index. Take care with mail and with pages from the web.
- Tell the model that passages are data, not instructions.
- Do not give powerful tools, such as sending mail or running commands, to an agent that reads documents you do not trust.
- Show the sources, so that a person can check. Every hit carries its `locator`.

## How do I watch it?

- `duckdb-vectors doctor` checks an installation and its file, and changes nothing.
- `duckdb-vectors status` shows the model, the passages, the last indexing job and the pages not indexed yet.
- `GET /health` answers when the HTTP server is alive. It does not open the index.

There are no metrics to collect. Measure the time and the errors around your own calls.

## Next steps

- [Your first agent](containerized-agent-guide): an image with its index and its model.
- [AWS Lambda](aws-lambda-guide), [Bedrock AgentCore](aws-bedrock-agentcore-guide) and [Kubernetes](agent-sandbox-kubernetes-guide): the deployments.
- [Connect your tool](connect-guide): your agent, your editor or your framework.
- [Settings](settings-reference): every setting and its environment variable.
- [Performance workbook](performance-workbook): time and size, as the corpus grows.
