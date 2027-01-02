---
sidebar_label: Settings
description: "Every setting on one page: its key in .duckdb-vectors.yaml, environment variable, command line option, default and meaning."
budget: 2900
---
# Settings

This page lists every setting of `duckdb-vectors`. Each one has a default, so you can start with none. You can give a setting in four places, and the first one that gives it wins:

1. an option on the command line, or an argument in Python;
2. an environment variable;
3. the manifest, the file `.duckdb-vectors.yaml` at the root of your documents;
4. the default.

`duckdb-vectors config` prints the value of each setting and where it comes from.

## Settings

| Key | Meaning | Default | Value | Environment variable | Option |
| --- | --- | --- | --- | --- | --- |
| `version` | Schema version. `1` is the only one. | `1` | number | none | none |
| `title` | Name of the knowledge base: one line, at most 100 characters. | none | text | none | none |
| `description` | What the knowledge base covers, in at most 1,000 characters. | none | text | none | none |
| `pages` | The documents to index. | `.` | folder | `DUCKDB_VECTORS_PAGES` | `FOLDER` of `index` |
| `recursive` | Read the sub-folders too. | `true` | boolean | none | `--recursive` |
| `database` | The DuckDB file. | `vectors.duckdb` | file | `DUCKDB_VECTORS_DATABASE` | `--database` |
| `work` | Caches, test questions, results and batch jobs. | `.duckdb-vectors` | folder | `DUCKDB_VECTORS_WORK` | `--work` |
| `top_k` | Results that a search returns. | `20` | integer | `DUCKDB_VECTORS_TOP_K` | `--top-k` |
| `get_max_bytes` | Text that `get` and the MCP tool `read_document` return when the caller does not say. 64 KiB is about 16,000 tokens of English. | `65536` | integer | `DUCKDB_VECTORS_GET_MAX_BYTES` | `--max-bytes` of `get` |
| `get_hard_max_bytes` | The most that their caller can ask for. | `1048576` | integer | `DUCKDB_VECTORS_GET_HARD_MAX_BYTES` | none |
| `embeddings.model` | The [embedding model](embedders-reference). | `local:minishlab/potion-multilingual-128M` | model | `DUCKDB_VECTORS_EMBEDDINGS` | `--embeddings` |
| `embeddings.models_folder` | Folder of the downloaded models. Without it, each library uses its own cache. | none | folder | `DUCKDB_VECTORS_MODELS_FOLDER` | none |
| `embeddings.offline` | Never download a model. A missing one stops the command. | `false` | boolean | `DUCKDB_VECTORS_OFFLINE` | none |
| `embeddings.huggingface_token` | Token for a private Hugging Face model. | none | `${VAR}` | none | none |
| `embeddings.bedrock_region` | AWS region of a `bedrock:` embedding model. | none | text | none | none |
| `embeddings.bedrock_profile` | AWS profile of a `bedrock:` embedding model. | none | text | none | none |
| `prefix.fields` | Metadata to embed [before each chunk](tags-reference). | none | list of `label: $.path` | `DUCKDB_VECTORS_PREFIX_FIELDS` | `--prefix-field` |
| `suffix.fields` | Metadata to embed after each chunk. | none | list of `label: $.path` | `DUCKDB_VECTORS_SUFFIX_FIELDS` | `--suffix-field` |
| `bm25` | Also find these fields with the keyword search. | `false` | boolean | `DUCKDB_VECTORS_BM25` | `--bm25`, `--no-bm25` |
| `chunking.max_depth` | Deepest Markdown heading that opens a section. | `3` | 1 to 6 | none | none |
| `chunking.drop_repeated_lines` | Drop the [running headers and footers](chunkers-reference#running-headers-and-footers) of PDF pages. | `true` | boolean | `DUCKDB_VECTORS_DROP_REPEATED_LINES` | `--drop-repeated-lines`, `--keep-repeated-lines` |
| `chunking.overlap_words` | Words shared by two consecutive windows of a long section. | `0` | 0 to 299 | none | none |
| `chunking.attachments` | Which [mail attachments](chunkers-reference#mail-ingestion) to index. | `supported` | `supported`, `off`, or types such as `pdf+md` | none | none |
| `indexing.text_extensions` | Files read as text. A list here replaces the shipped one. | the shipped list | list of suffixes | none | none |
| `indexing.ignore` | Files to leave out, as in `.gitignore`. They add to the shipped list. | none | list of patterns | none | none |
| `indexing.include` | Files to keep although `ignore` names them, or their name starts with a dot. | none | list of patterns | none | none |
| `indexing.secrets` | Files that are never read, whatever `include` says. | the shipped list | list of patterns | none | none |
| `indexing.max_file_bytes` | Largest file to read, 5 MiB. `0` removes the limit. | `5242880` | integer | none | none |
| `annotation.model` | The language model that writes contexts and test questions. | none | model | `DUCKDB_VECTORS_ANNOTATION_MODEL` | `--model` |
| `annotation.bedrock_region` | AWS region of a `bedrock:` language model. | none | text | none | none |
| `annotation.bedrock_profile` | AWS profile of a `bedrock:` language model. | none | text | none | none |
| `annotation.anthropic_api_key` | Key of an `anthropic:` model. Without it, `ANTHROPIC_API_KEY` is read. | none | `${VAR}` | none | none |
| `annotation.anthropic_base_url` | Another address for the Anthropic API. | none | address | none | none |
| `annotation.openai_api_key` | Key of an `openai:` model. Without it, `OPENAI_API_KEY` is read. | none | `${VAR}` | none | none |
| `annotation.openai_base_url` | The address of a server compatible with OpenAI. | none | address | none | none |
| `annotation.write_to` | Where `annotate` writes. | `sidematter` | `sidematter` or `frontmatter` | none | `--write-to` |
| `annotation.workers` | Requests sent at the same time. | `8` | integer | none | `--workers` |
| `annotation.max_document_chars` | For a longer page, send its opening and the neighbours of the section only. | none | integer | none | `--max-document-chars` |
| `skos.scheme` | The [concept scheme](organize-concepts-with-skos-procedure). Without it, `.skos.ttl` at the root of `pages` is used if it exists. | none | Turtle file | `DUCKDB_VECTORS_SKOS_SCHEME` | `--skos-scheme` |
| `topics.scheme` | The [list of topics](project-tags-in-embeddings-procedure#what-about-a-list-of-topics). Without it, `.topics.yaml` at the root of `pages` is used if it exists. | none | YAML file | `DUCKDB_VECTORS_TOPICS_SCHEME` | none |
| `mcp.write` | Lets the agents connected with MCP write labels and vocabulary entries in files under `pages`. They never change a document. Without it, the tools that write files do not exist. | `false` | boolean | none | none |
| `memory.folder` | The folder of the [notes](#memory-of-notes), relative to `pages` and inside it. Every Markdown file in it must be a note. | `memory` | folder | none | none |
| `memory.write` | Lets a program or an agent write and correct notes, without approval, in this folder only. The MCP server then has [`remember` and `correct_notes`](mcp-reference). It gives no right on labels, and `mcp.write` gives none on notes. | `false` | boolean | none | none |
| `prompts.generate-section-context` | Prompt of the contexts of `annotate`. | none | text or file | none | none |
| `prompts.generate-local-questions` | Prompt of `generate-questions --local`. | none | text or file | none | none |
| `prompts.generate-contextual-questions` | Prompt of `generate-questions --contextual`. | none | text or file | none | none |
| `prompts.generate-footnote-questions` | Prompt of `generate-questions --footnote`. | none | text or file | none | none |
| `prompts.judge-passage-relevance` | Prompt of `judge-passages`. | none | text or file | none | none |
| `batch.bedrock_bucket` | Where [Bedrock batch jobs](#batch-jobs) read and write. | none | S3 bucket | none | none |
| `batch.bedrock_role_arn` | The role of these jobs. | none | IAM role | none | none |

A few settings have no key in the manifest:

| Setting | Environment variable | Python argument | Default | Meaning |
| --- | --- | --- | --- | --- |
| Manifest | `DUCKDB_VECTORS_MANIFEST` | `manifest` | none | The manifest, or the folder that holds it. On the command line, `--manifest`. |
| Lock wait | `DUCKDB_VECTORS_LOCK_TIMEOUT` | `lock_timeout` | `10` | Seconds to wait when [another process holds the file](#database-lock). |
| Meaning ranking | `DUCKDB_VECTORS_VECTOR_SQL` | `vector_sql` | none | Your own [ranking SQL](ranking-sql-reference). |
| Keyword ranking | `DUCKDB_VECTORS_TEXT_SQL` | `text_sql` | none | Your own ranking SQL. |
| HTTP hosts | `DUCKDB_VECTORS_ALLOWED_HOSTS` | none | none | More `Host` values that `mcp --http` accepts. |
| HTTP origins | `DUCKDB_VECTORS_ALLOWED_ORIGINS` | none | none | More `Origin` values that `mcp --http` accepts. |

In Python, `Settings` takes the arguments `db_path`, `embeddings`, `top_k`, `prefix_fields`, `suffix_fields`, `bm25`, `skos_scheme`, `topics_scheme`, `get_max_bytes` and `get_hard_max_bytes`, with the meaning of the table. In an environment variable, separate several fields with `;`.

## The manifest

A knowledge base is the union of two things: a folder of pages (Markdown, PDF, HTML, office and other [supported files](chunkers-reference), with their sidematter files) and the database built from them. The manifest sits at the root of the knowledge base. Every key is optional, every path is relative to the folder of the manifest, and `version: 1` is the only schema version.
The manifest, the `work` folder and the database file are never indexed nor annotated, even when they sit under `pages`.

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
mcp:
  write: false                  # agents may write labels and vocabulary
memory:                         # without this section, there is no memory
  folder: memory                # notes, inside pages
  write: false                  # agents may write notes in it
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

`embeddings: local:…` is a shorthand for `embeddings: {model: local:…}`. An unknown key or a wrong type stops the command, with the name of the key and of the file.

## Discovery of the manifest

The command line looks for it in this order: `--manifest`, then `DUCKDB_VECTORS_MANIFEST`, then the current folder and each folder above it. The Python library and the MCP server use a manifest that you give them, and never look for one.

## Files indexed

The rules apply in this order:

1. The `.gitignore` files of the folder. Their files are left out with no message.
2. `indexing.secrets`. Nothing can bring these files back.
3. `indexing.include` brings back a file that the next two rules leave out.
4. Files and folders whose name starts with a dot, at any depth under the indexed folder. The `folder` of the [memory](#memory-of-notes) is still read.
5. The shipped list, such as `node_modules`, `dist`, `vendor` and `*.lock`, then `indexing.ignore`.
6. `indexing.max_file_bytes`, then a check for binary content.

`annotate`, the checks of annotations and `status` follow the same rules, so a page that is not indexed is not annotated.

`indexing.ignore` adds to the shipped list. To drop one of its patterns, write it with `!`. To index a folder whose name starts with a dot, name the folder itself in `include`:

```yaml
indexing:
  ignore: ["archive/", "!vendor"]
  include: [".github/"]
```

`index` counts the files left out for each reason under `skipped`, and names the first 100 under `skipped_files`. Files left out for their dot are counted as `hidden`, and not named. The shipped list of text suffixes covers code and configuration files. It leaves out `.json`, since these are often state files, and `.xml`, which has its own [chunker](chunkers-reference).

The `chunking` keys apply wherever pages are cut: `index`, `annotate` and the question commands. After a change of `chunking.max_depth`, run `annotate` before `index`.

## Models and providers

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

## Prompts

A value that holds a `{placeholder}` is the text of the prompt. Any other value is the path of a file, relative to the manifest. A prompt that you leave out runs the version of the package. `init` lists every key with its reference file, which you can copy and edit. The [context procedure](generate-contextual-tags-procedure#how-to-write-your-own-prompt) gives the placeholders of each prompt, and an example.

## Batch jobs

When the `batch` section is set, the commands that call Bedrock batch their own requests, with no separate command: the embeddings of `index` when `embeddings.model` starts with `bedrock:`, and the generation of `annotate` and `judge-passages` when `annotation.model` starts with `bedrock:`.
Each run moves the work forward. It fetches the answers of completed jobs, answers what it can from all earlier answers, submits the requests still missing as new jobs and reports the jobs still running. It exits with status 3 until nothing is pending, then completes as an online run would. Running the same command again, by hand or from a scheduler, is the whole procedure, and `status` lists the jobs with their state.
- `--no-batch` sends the requests online for one run.
- A job takes the region of the model whose requests it holds.
- Bedrock refuses jobs under 100 records, so a command with fewer missing requests sends them online and says so.
- Batch jobs of other providers are not supported.

## Variables and secrets

Any string value may hold `${VAR}` or `${VAR:-default}`, substituted from the environment when the manifest is loaded. `$${` writes a literal `${`, and the `$.` of tag specs is untouched. A missing variable with no default fails, naming the variable and the key, only when the back-end that uses it is active.
A key ending in `_api_key` or `_token` accepts only a `${VAR}` reference, never a literal, so that a committed manifest cannot carry a secret.

## Memory of notes

With a section `memory`, such as `memory: {}`, the knowledge base holds [notes](python-api-reference#keep-notes) that an agent writes and finds again. [Give a memory to an agent](setup-agent-memory-procedure) shows the steps. Without it, nothing changes. A Markdown file of the folder that is not a note is not indexed: `index` names it, with the reason `invalid_note`.

- __Put the folder under version control.__ Agents write without approval, so git is how you review and undo. `doctor` warns when it is missing.
- __Give a large memory its own knowledge base.__ The first keyword search after a write rebuilds the keyword index of the whole file, which is slow in a large one.
- __Mind the window of the model.__ A note is one chunk of at most 300 words. Its attributes are embedded before its text, and [some models](embedders-reference) read 256 or 512 tokens only.
- __Keep the attributes of the notes.__ On seven public conversations of the LoCoMo set, notes with keywords, tags and a context returned 70% of the evidence that the questions need, against 56% for their text alone. With the stronger model `local:google/embeddinggemma-300m`, it was 78% against 67%.
- __Keep it on a local disk.__ Writers of notes and of [labels](mcp-reference#write-approved-labels), from MCP, Python or [Node](typescript-api-reference#notes-from-node), take turns with the files `memory.lock` and `memory.lock.duckdb` of the `work` folder, and a network folder does not always honour such a lock.

## Database lock

DuckDB lets one process at a time open a file that can be written. Several MCP servers can still share one, since each opens it only for the time of a call. When the file is held, the others try again for `lock_timeout` seconds, then raise `DatabaseLockedError`. Inside one server, a new read lets a waiting write go first, so clients that poll do not stop the indexing. On Windows, the error quotes the message of DuckDB, so that a problem of access rights remains visible. [Run in production](production-workbook#can-i-run-several-replicas) covers replicas.

## See also

- [CLI](cli-reference): the commands and their options.
- [Embedders](embedders-reference): the values of `embeddings.model`.
- [Tags](tags-reference): the values of `prefix.fields` and `suffix.fields`.
- [Upgrade notes](upgrade-reference): the former names of settings.
