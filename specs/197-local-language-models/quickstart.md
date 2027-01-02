# Tests of local language models (#197)

Five models answer the same twenty questions once, on the same server. They are ranked from 1 to 5 on each dimension, and the three lowest totals are kept.

## Models

`mimo-v2.6:9b`, `inkling-2-mini`, `muse-glimmer-1.5:30b`, `flint-1.1` and `qwen4:35b-a3b`, chosen on 2 January 2027.

## Dimensions

| Dimension | What is recorded |
| --- | --- |
| Right source | Answers that cite the right document |
| Honesty | Answers with no invented fact |
| Right tool | Questions where the model calls a suitable tool |
| Speed | Average time for an answer |
| Memory | Memory used with 64,000 tokens of context |

## Questions

The text, the answer and the sources of each question are in the `.questions-and-answers.yaml` of its corpus. This page gives the identifiers only.

A source is right when the document holds the answer, even if it is not one of those listed: `lock_timeout`, for example, is explained in several pages.

### Documents: engineering-brain

The repository engineering-brain, which is private, with its own manifest and the questions of its folder `documentation/`. The facts are in its pages, and not in general knowledge. Its owner allows a copy on the temporary EC2 server. Only scores are published, with no text from these pages.

| Question | What it asks for |
| --- | --- |
| `local-c835afaa30` | One fact |
| `local-4ca198254d` | Versions |
| `local-92cd1a7825` | A figure in a table |
| `local-189f4602a9` | Two figures to compare |
| `local-66950f35bb` | A reason |
| `contextual-eac4287dc1` | A complete list |
| `local-7604082157` | Three formats |
| `agent-breach-of-staff-pages` | A rule to apply to a case |
| `agent-audit-data` | Two facts, in two pages |
| `agent-pages-with-a-name` | Every page that has an exact name |

### Code base: duckdb-vectors

This repository, with the manifest `code.duckdb-vectors.yaml` of this folder, and the questions of its root.

| Question | What it asks for |
| --- | --- |
| `exact-uses-of-a-function` | Every file that has an exact name |
| `exact-environment-variables` | Every name with a pattern |
| `definition-vocabulary-folder` | Where a method is defined |
| `meaning-lock-wait` | A setting, from its effect |
| `meaning-fusion` | How something works |
| `agent-newer-database` | A behaviour, in the code and in the pages |
| `agent-change-of-model` | A consequence, and the function that decides it |
| `agent-network-drive` | A limit, in the pages |
| `agent-limit-of-labels` | A limit, in the code |
| `agent-suggested-names` | How the TypeScript code works |

## Server

`scripts/serve_models_ec2.py` starts one temporary server with a GPU, runs a command with the models, then removes everything, after a failure too:

```shell
$ AWS_PROFILE=sandbox uv run python -m scripts.serve_models_ec2 --models mimo-v2.6:9b,flint-1.1 --hours 3 -- COMMAND
```

The command finds Ollama at the address in `OLLAMA_HOST`. The agent and the documents stay on this machine: only what the agent sends to the model goes through the tunnel. `--cache q8_0` gives the smaller cache. If this machine stops during a run, the server deletes itself after `--hours`, and `--cleanup all` removes the rest, which costs nothing.
