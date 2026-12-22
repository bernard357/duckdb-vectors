---
description: "The .duckdb-vectors.yaml manifest: every key, the model prefixes, batch jobs, variables, discovery and precedence."
---
# Manifest
A manifest is the optional file `.duckdb-vectors.yaml` that holds the settings of one knowledge base, so that no command needs a flag. This page lists every key, and is the only place that does.
## Knowledge base
A knowledge base is the union of two things: a folder of pages (Markdown, PDF, HTML, office and other [supported files](chunkers-reference), with their sidematter files) and the database built from them. The manifest sits at the root of the knowledge base. Every key is optional, every path is relative to the folder of the manifest, and `version: 1` is the only schema version.
The manifest, the `work` folder and the database file are never indexed nor annotated, even when they sit under `pages`.
## Example

```yaml
# yaml-language-server: $schema=https://bernard357.github.io/duckdb-vectors/manifest.schema.json
version: 1
pages: .                        # folder of documents
recursive: true
database: vectors.duckdb
work: .duckdb-vectors           # caches, questions, results, batch queue
top_k: 20
get_max_bytes: 65536            # default text cap of get
get_hard_max_bytes: 1048576     # ceiling a get request is clamped to
embeddings:
  model: local:minishlab/potion-multilingual-128M
prefix:                         # embedded before the chunk text
  fields:
    - "breadcrumbs: $.breadcrumbs"
    - "context: $.context"
suffix:                         # embedded after the chunk text
  fields:
    - "notes: $.notes"
bm25: true                      # match the projected words in keyword search
chunking:
  max_depth: 3                  # deepest heading that opens a section
  drop_repeated_lines: true     # drop running headers and footers of PDF pages
  overlap_words: 0              # words shared by consecutive windows; 0 is disjoint
  attachments: supported        # mail attachments: supported, off or a +-list
indexing:                       # which repository files a walk reads
  text_extensions: [.py, .m]    # replaces the shipped list; MATLAB .m is in it
  # ignore, include and secrets default to the shipped patterns
  max_file_bytes: 5242880       # 5 MiB; 0 disables the cap, checked before the read
annotation:
  model: bedrock:eu.anthropic.claude-haiku-4-5-20251001-v1:0
  bedrock_region: ${AWS_REGION:-eu-central-1}
  anthropic_api_key: ${ANTHROPIC_API_KEY}     # ignored while the model is bedrock:
  write_to: sidematter
  workers: 8
  max_document_chars: 12000
skos:
  scheme: .skos.ttl             # SKOS concept scheme, proposed by assess-skos
topics:
  scheme: .topics.yaml          # topic vocabulary, proposed by assess-topics
prompts:                        # init lists every key, commented out
  generate-local-questions: prompts/local-questions.md   # a copy, tuned
  generate-section-context: |   # or the text itself
    <document>
    {document}
    </document>

    Situate this section within the page in one sentence of at most 20 words,
    in the language of the page. Answer with the sentence only.

    <chunk>
    {chunk}
    </chunk>
batch:
  bedrock_bucket: ${BATCH_BUCKET}
  bedrock_role_arn: ${BATCH_ROLE_ARN}
```

`duckdb-vectors init` writes a commented version of this file, and `duckdb-vectors config --schema` prints its JSON Schema. The first line of the example lets an editor complete and check the file.
## Keys

| Key | Type | Default | Environment variable | Flag |
| --- | --- | --- | --- | --- |
| `version` | `1` | `1` | none | none |
| `pages` | folder | `.` | `DUCKDB_VECTORS_PAGES` | `FOLDER` of `index` |
| `recursive` | boolean | `true` | none | `--recursive` |
| `database` | file | `vectors.duckdb` | `DUCKDB_VECTORS_DATABASE` | `--database` |
| `work` | folder | `.duckdb-vectors` | `DUCKDB_VECTORS_WORK` | `--work` |
| `top_k` | integer | `20` | `DUCKDB_VECTORS_TOP_K` | `--top-k` |
| `get_max_bytes` | integer | `65536` | `DUCKDB_VECTORS_GET_MAX_BYTES` | `--max-bytes` of `get` |
| `get_hard_max_bytes` | integer | `1048576` | `DUCKDB_VECTORS_GET_HARD_MAX_BYTES` | none |
| `embeddings.model` | model | `local:minishlab/potion-multilingual-128M` | `DUCKDB_VECTORS_EMBEDDINGS` | `--embeddings` |
| `embeddings.models_folder` | folder | none | `DUCKDB_VECTORS_MODELS_FOLDER` | none |
| `embeddings.offline` | boolean | `false` | `DUCKDB_VECTORS_OFFLINE` | none |
| `prefix.fields` | list of `label: $.path` | none | `DUCKDB_VECTORS_PREFIX_FIELDS` | `--prefix-field` |
| `suffix.fields` | list of `label: $.path` | none | `DUCKDB_VECTORS_SUFFIX_FIELDS` | `--suffix-field` |
| `bm25` | boolean | `false` | `DUCKDB_VECTORS_BM25` | `--bm25/--no-bm25` |
| `chunking.max_depth` | integer from 1 to 6 | `3` | none | none |
| `chunking.drop_repeated_lines` | boolean | `true` | `DUCKDB_VECTORS_DROP_REPEATED_LINES` | `--drop-repeated-lines/--keep-repeated-lines` |
| `chunking.overlap_words` | integer from 0 to 299 | `0` | none | none |
| `chunking.attachments` | `supported`, `off` or a `+`-separated MIME list | `supported` | none | none |
| `indexing.text_extensions` | list of suffixes | the shipped list, MATLAB `.m` included | none | none |
| `indexing.ignore` | list of gitignore-style patterns | the shipped list | none | none |
| `indexing.include` | list of gitignore-style patterns | none | none | none |
| `indexing.secrets` | list of gitignore-style patterns | the shipped list | none | none |
| `indexing.max_file_bytes` | integer, at least 0 (0 disables the cap) | `5242880` | none | none |
| `annotation.model` | model | none | `DUCKDB_VECTORS_ANNOTATION_MODEL` | `--model` |
| `annotation.write_to` | `sidematter` or `frontmatter` | `sidematter` | none | `--write-to` |
| `annotation.workers` | integer | `8` | none | `--workers` |
| `annotation.max_document_chars` | integer | none | none | `--max-document-chars` |
| `skos.scheme` | Turtle file | `.skos.ttl` in `pages`, when it exists | `DUCKDB_VECTORS_SKOS_SCHEME` | `--skos-scheme` |
| `topics.scheme` | YAML file | `.topics.yaml` in `pages`, when it exists | `DUCKDB_VECTORS_TOPICS_SCHEME` | none |
| `prompts.generate-section-context` | prompt text or file | `contextual-header.v1`, Anthropic's Contextual Retrieval prompt | none | none |
| `prompts.generate-local-questions` | prompt text or file | `query-local.v2` | none | none |
| `prompts.generate-contextual-questions` | prompt text or file | `query-contextual.v2` | none | none |
| `prompts.generate-footnote-questions` | prompt text or file | `query-footnote.v1` | none | none |
| `prompts.judge-passage-relevance` | prompt text or file | `relevance-judge.v1` | none | none |
| `batch.bedrock_bucket` | S3 bucket | none | none | none |
| `batch.bedrock_role_arn` | IAM role ARN | none | none | none |

`chunking` applies wherever pages are cut: `index`, `annotate` and the question commands. `chunking.max_depth` applies to Markdown pages, and also sets the sections that `annotate` writes `breadcrumbs` and `notes` for, and `annotate --check` reports pages to refresh after it changes. `chunking.drop_repeated_lines` applies to PDF pages: the [chunkers reference](chunkers-reference#running-headers-and-footers) says which lines are dropped. `chunking.overlap_words` applies to the Markdown, PDF, text and code pages: it is the words shared by two consecutive windows of a long body, and `0`, the default, makes them disjoint, which the [chunkers reference](chunkers-reference#reassembling-chunks) explains with the reassembly matrix. `chunking.attachments` applies to mail: `supported` indexes the attachments a registered chunker claims, `off` keeps their names only, and a `+`-separated list such as `pdf+md` restricts content indexing to those types; the [chunkers reference](chunkers-reference#mail-ingestion) gives the metadata.
`indexing` decides which files a repository walk reads. `text_extensions` are the suffixes the text chunker claims, on top of `text/plain` and `text/csv`: the shipped list covers code and configuration, MATLAB `.m` included, and leaves `.json` and `.xml` out (JSON state files are common, and XML is claimed by its own chunker). `ignore`, `include` and `secrets` are gitignore-style patterns: the repository's `.gitignore` files always apply first and silently, then secrets (which no include overrides), then `include` (which re-includes a path skipped by `ignore`), then `ignore`. `max_file_bytes` caps one file, checked before it is read, and `0` disables the cap; a file whose first bytes hold a NUL byte is skipped as binary. `index` counts the skipped files per reason under `skipped` and names the first 100 of them, with their path, size and reason, under `skipped_files`.
`skos.scheme` and `topics.scheme` default to the dot files at the root of `pages`, so a vocabulary travels with the collection it describes. A legacy `skos.ttl` and `skos.yaml` are still read when the dot files are absent, with a warning.
`prefix.fields` and `suffix.fields` place each projected value before or after the chunk text that is embedded; the [tags reference](tags-reference) explains both. The keys `tags`, `chunking.footnotes` and `chunking.note_words` were removed: a manifest that still holds one fails with a message that names its replacement.
`prompts` holds one key per prompt that a knowledge base tunes; a prompt left out runs its packaged version, and gets its next version with the package. `generate-section-context` writes the context of each Markdown section and each PDF page for `annotate`. `generate-local-questions`, `generate-contextual-questions` and `generate-footnote-questions` write the questions of `generate-questions --local`, `--contextual` and `--footnote`, and `judge-passage-relevance` grades the passages of `judge-passages`. A value is the text of the prompt when it holds a `{placeholder}`, otherwise the path of a file, relative to the manifest. The text is the user message, and must hold the placeholders of the packaged prompt, which the table of the [model contexts workbook](model-context-workbook#how-do-i-tune-the-prompt) lists. `{document}` comes before the others: the page is sent once as a cached prefix, up to the end of the paragraph that holds it. A file that starts with a front matter and has `## System` and `## User` sections, like the packaged prompts, also sets the system message. A missing file, a missing or unknown placeholder, or an unknown key under `prompts` fails with the key path. `init` lists every key, commented out, set to the path of its reference file and followed by its label, such as `contextual-header.v1`: open the file to read the prompt, and copy it beside the manifest to tune it. The reference files are in [`fixtures/prompts/`](https://github.com/bernard357/duckdb-vectors/tree/main/fixtures/prompts), and ship with the package. The [model contexts workbook](model-context-workbook#how-do-i-tune-the-prompt) explains when and how.
`embeddings.models_folder` and `embeddings.offline` let a knowledge base run with no network: the [embedders reference](embedders-reference#offline-use) explains both.
`embeddings: local:…` is a shorthand for `embeddings: {model: local:…}`. An unknown key, a wrong type or a `version` other than 1 fails with the key path and the file path.
`DUCKDB_VECTORS_LOCK_TIMEOUT`, `DUCKDB_VECTORS_VECTOR_SQL` and `DUCKDB_VECTORS_TEXT_SQL` keep working and have no manifest key.

## Models and provider attributes
`embeddings.model` and `annotation.model` are `provider:model` strings. The prefix selects the back-end. The attributes named `<provider>_<attribute>` in the same section go to that back-end only; the attributes of other providers are validated and ignored, so switching provider is a one-line change. `duckdb-vectors config` shows which attributes are active.

| Section | Prefix | Attributes | Extra |
| --- | --- | --- | --- |
| `embeddings` | `local:<model>` | none | none (core install, through fastembed) |
| `embeddings` | `huggingface:<repo>` | `huggingface_token` | none |
| `embeddings` | `bedrock:<model>` | `bedrock_region`, `bedrock_profile` | `bedrock` |
| `annotation` | `bedrock:<model or inference profile>` | `bedrock_region`, `bedrock_profile` | `bedrock` |
| `annotation` | `anthropic:<model>` | `anthropic_api_key` (default `${ANTHROPIC_API_KEY}`), `anthropic_base_url` | `anthropic` |
| `annotation` | `openai:<model>` | `openai_api_key` (default `${OPENAI_API_KEY}`), `openai_base_url` | `openai` |
| `annotation` | `fake` | none | none |

`openai_base_url` reaches any OpenAI-compatible server: Azure OpenAI, OpenRouter, Mistral, Ollama, vLLM or LM Studio. `fake` is a deterministic stand-in with no network, for tests. The former `fastembed:` and `hf:` prefixes stay accepted as aliases of `local:` and `huggingface:`; see the [embedders reference](embedders-reference). Without `annotation.model`, `generate-questions` and `judge-passages` stop and explain how to configure one, and `annotate` writes only the annotations that need no model.

## Batch
When the `batch` section is set, the commands that call Bedrock batch their own requests, with no separate command: the embeddings of `index` when `embeddings.model` starts with `bedrock:`, and the generation of `annotate` and `judge-passages` when `annotation.model` starts with `bedrock:`.
Each run moves the work forward. It fetches the answers of completed jobs, answers what it can from all earlier answers, submits the requests still missing as new jobs and reports the jobs still running. It exits with status 3 until nothing is pending, then completes as an online run would. Running the same command again, by hand or from a scheduler, is the whole procedure, and `status` lists the jobs with their state.
- `--no-batch` sends the requests online for one run.
- A job takes the region of the model whose requests it holds.
- Bedrock refuses jobs under 100 records, so a command with fewer missing requests sends them online and says so.
- Batch jobs of other providers are not supported.
## Variables and secrets
Any string value may hold `${VAR}` or `${VAR:-default}`, substituted from the environment when the manifest is loaded. `$${` writes a literal `${`, and the `$.` of tag specs is untouched. A missing variable with no default fails, naming the variable and the key, only when the back-end that uses it is active.
A key ending in `_api_key` or `_token` accepts only a `${VAR}` reference, never a literal, so that a committed manifest cannot carry a secret.
## Discovery and precedence
The manifest is found from, in order:
1. the flag `--manifest PATH`, a manifest file or a folder that holds `.duckdb-vectors.yaml`;
2. the variable `DUCKDB_VECTORS_MANIFEST`, with the same meaning;
3. a walk up from the current folder to the filesystem root, as git finds `.git`.
Without a manifest, every command behaves as it did before. The Python library and the MCP server accept a manifest but never search for one implicitly.
A value resolves with the precedence flag > `DUCKDB_VECTORS_*` variable > manifest > default, so that containers and CI can override a manifest baked into an image or committed with the pages. `duckdb-vectors config` shows the origin of each value.
## See also
- [Configuration reference](configuration-reference): the environment variables and the precedence rule.
- [CLI reference](cli-reference): the commands that read the manifest.
- [Embedders reference](embedders-reference): the values of `embeddings.model`.
- [Tags reference](tags-reference): the values of `prefix.fields` and `suffix.fields`.
