# Generate contextual tags with a model

Your pages carry too little metadata for [projected tags](project-tags-in-embeddings-procedure) to separate them, and the search still returns passages from the wrong document or the wrong section. A language model can read each page once, offline, and write for each section a short context that situates it in its page. This is Anthropic's [Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval), moved upstream of indexing: the contexts are written once into sidematter files, and no model runs while you index or search. This procedure writes the contexts, keeps them fresh when pages change, and covers the derived page tags as an option.

It is the third and fourth layer of the [troubleshooting procedure](troubleshoot-retrieval-procedure). Measure each step on your own questions with the [evaluation procedure](evaluate-retrieval-procedure), because a context costs model calls, and a longer text to embed.

- [What does the model write?](#what-does-the-model-write)
- [What do you need?](#what-do-you-need)
- [Step 1: write the section contexts](#step-1-write-the-section-contexts)
- [Step 2: index with the contexts](#step-2-index-with-the-contexts)
- [How to tag PDF files?](#how-to-tag-pdf-files)
- [How to keep tags fresh?](#how-to-keep-tags-fresh)
- [How to use batch inference?](#how-to-use-batch-inference)
- [What does it cost?](#what-does-it-cost)
- [What gain can you expect?](#what-gain-can-you-expect)
- [How to move tags written to the front matter?](#how-to-move-tags-written-to-the-front-matter)
- [Option: derive page tags](#option-derive-page-tags)
- [Follow-up](#follow-up)

## What does the model write?

For each section, the model reads the whole page and writes the short context that situates the section in it. The prompt is the one of Anthropic, word for word. The page is sent once as a cached prompt prefix, and read from the cache for its other sections. The result is a sentence of about 50 words, for example "The backoff settings of the Cedar deployment runbook, which ...".

The scripts write it to a sidematter file next to the page, named after it with `.sidematter.yaml` added. The [workbook](tagged-retrieval-workbook#where-can-tags-live-besides-the-front-matter) defines sidematter once, with its merge rules. Here is what the scripts add:

```text
pages/
  retry-policy.md
  retry-policy.md.sidematter.yaml
```

```yaml
# retry-policy.md.sidematter.yaml
crc: 3f9a1c02             # fingerprint of the page text, written by the scripts
sections:                  # per-section metadata, keyed by section path
  retry-policy/backoff:
    retrieval:
      context: The backoff settings of the Cedar deployment runbook, which ...
```

Values that a model derives go under the key `retrieval`, which says what they are for. They never mix with tags that people wrote. The scripts never commit: review the diff before you do.

## What do you need?

- A clone of this repository with `make setup` done.
- AWS credentials allowed to call Claude Haiku 4.5 on Amazon Bedrock. The scripts use the `eu.anthropic.claude-haiku-4-5-20251001-v1:0` inference profile from `eu-central-1` by default, and `--model` and `--region` change it. Pages are sent to the model. If they are private, check that the region fits your obligations.
- A copy of the pages to work on. The scripts write a sidematter file next to each page, or with `--write-to frontmatter` rewrite the front matter in place, so run them on a working copy or a branch.
- To try the path first without AWS, add `--model fake` to `KB_ARGS`. A deterministic stand-in answers in the expected shape, and its contexts are not meaningful. On the eight pages of `fixtures/tagged/`, it completes in seconds.

Each target takes `KB`, the folder of pages, and `WORK`, a folder for caches and results (default `tmp/kb/<folder name>`). Extra options go through `KB_ARGS`. Every model answer is cached on disk by content, so a re-run costs nothing and an edited page costs only that page.

## Step 1: write the section contexts

Start with a dry run. It writes the contexts to `WORK/contexts.json` only, so that you can read them and count the calls:

```shell
$ make kb-context KB=pages KB_ARGS="--dry-run"
$ make kb-context KB=pages
```

Without `--dry-run`, the contexts go into the `sections` key of the sidematter file of each page. With `--write-to frontmatter`, they go into the front matter of the page instead. Pages whose `crc` is current are skipped.

A page much longer than the model needs, such as a 300-page filing, can be bounded with `KB_ARGS="--max-document-chars 12000"`. The model then sees the opening of the page and the neighbourhood of the section, instead of the whole page. For a large folder, add `--batch`.

Read a sample before you go on. Pick ten sections, and check that each context names what its section loses when it is cut from its page.

## Step 2: index with the contexts

The context is a tag like any other. Index it in the embedding and in the keyword index:

```shell
$ duckdb-vectors index ./pages --recursive --db knowledge.duckdb \
    --tag-field "context: $.retrieval.context" --tag-bm25
```

In our runs the keyword index carried a large share of the gain, so we recommend `--tag-bm25`. Keep the prefix short: the context is about 50 words, so add few other tags next to it. The `tags` report of the [projection procedure](project-tags-in-embeddings-procedure#how-to-read-the-tags-report) warns when prefix and chunk probably exceed the input window of the model. Note that it always calls a context decorative, since a context differs on every section. Ignore that verdict, and judge the context on your questions.

## How to tag PDF files?

`kb-context` and `kb-tags` tag PDF files in the same run as Markdown pages: they list both kinds together, so a mixed folder needs no separate command. A PDF has no front matter and the scripts never modify it, so everything goes to its sidematter file, whatever `--write-to` says:

```text
reports/
  annual-report.pdf
  annual-report.pdf.sidematter.yaml
```

```yaml
# annual-report.pdf.sidematter.yaml
crc: 333db27a              # CRC32 of the bytes of the PDF file
retrieval:                 # document tags derived by kb-tags
  product: Cedar
pages:                     # per-page metadata, keyed by the 1-based page number
  1:
    retrieval:
      context: The opening page of the Beacon annual report 2024, which ...
```

__Contexts.__ `kb-context` writes one context per page under `pages.<n>.retrieval.context`. The model reads the text of the whole document, cached as a prompt prefix, and the page to situate, so a page cut from a 300-page report still names its company and period. A page with no text gets no context. `--max-document-chars` bounds the document the same way as for Markdown. `--from-pack` applies a pack to PDF files with the same page keys, and refuses a page that the PDF does not have.

__Text and OCR.__ The scripts read pages through the same code as the indexer: the embedded text layer, or a local OCR for a scanned page. The OCR therefore runs again at tagging time on scanned pages, on top of the run at indexing time. A cached answer saves the model calls on a second run, and it does not save the OCR.

__Tags.__ The document information that the PDF declares (`title`, `author`, `subject`, `keywords`) stays native, and wins over a sidematter key on a collision, as for front matter.

## How to keep tags fresh?

Pages change, and a context written for an old text misleads the search. Each script that writes tags also writes a top-level `crc`: the CRC32 of the page body, as 8 hex digits. The front matter is left out, so that writing tags or the `crc` never changes it. Line endings and trailing spaces are normalized first, so formatting noise is not an edit.

The `crc` is written to the same file as the tags, and read from it. On the next run, a script skips a page when the stored `crc` matches the current body and the page already holds what the script writes: a context for every section for `kb-context`, a `retrieval` block for `kb-tags`. A page with no `crc` is tagged as before and gains one. `--force` ignores the `crc`. If you change `--max-document-chars` or the tag schema, then use `--force`, because the `crc` covers the text and not the settings.

Note two limits. The `crc` covers the whole body, so a typo fix retags the whole page, and an edit to front matter values does not. And there is a single `crc` per page: if you edit a page and run only one command, then it updates the `crc`, and the other command skips the page with stale tags. After editing pages, run both commands, or add `--force` to the second one. For a PDF file, the `crc` is the CRC32 of the bytes of the file, since there is no front matter to leave out. A re-saved PDF with the same text is a different file, and a change that touches only its metadata retriggers the tagging.

To find the stale pages, with no model call:

```shell
$ make kb-context KB=pages KB_ARGS="--check"
```

It lists the pages whose `crc` is missing or differs from the text, and exits with status 1 if there are any. We ran it on a copy of `fixtures/tagged/`: after `kb-context --model fake`, it reported "0 pages without a current crc", and after an edit of one page it listed that page and failed.

Use it to gate a pull request. The following GitHub Actions workflow checks out the pages and a tagged release of this repository, and fails when a page changed without new contexts. It is an example that you adapt: we did not run it as a workflow, only its command.

```yaml
name: check-contexts
on:
  pull_request:
    paths: ["pages/**"]
jobs:
  crc:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
        with:
          path: pages-repo
      - uses: actions/checkout@v5
        with:
          repository: bernard357/duckdb-vectors
          ref: v261127
          path: duckdb-vectors
      - uses: astral-sh/setup-uv@v7
      - name: Install the curation scripts
        run: make -C duckdb-vectors setup-python
      - name: List the pages without a current crc
        run: >
          make -C duckdb-vectors kb-context
          KB="$GITHUB_WORKSPACE/pages-repo/pages"
          KB_ARGS="--check"
```

If the check fails, then the author runs `make kb-context` and `make kb-tags` on the branch, reads the diff, and pushes the sidematter files.

## How to use batch inference?

Bedrock batch inference has its own quotas, far above the daily token quota of on-demand calls, and it costs half as much. It needs at least 100 requests per job and can take up to a day, though jobs of a few thousand requests usually finish within an hour. It also needs an S3 bucket in the region of the job, and a service role that lets `bedrock.amazonaws.com` read and write that bucket and invoke the model.

1. Run the step with `--batch`. It answers what it can from earlier answers, and queues the rest in `WORK/batch/pending.jsonl`. `kb-context` then stops with exit status 3, which `make` reports as an error.
2. Submit the queue and follow the jobs:

   ```shell
   $ make kb-batch KB=pages STEP=submit BATCH_BUCKET=my-bucket BATCH_ROLE_ARN=arn:aws:iam::123456789012:role/my-batch-role
   $ make kb-batch KB=pages STEP=status
   ```

3. When the jobs are `Completed`, fetch the answers, then run the step again, with `--batch`, to finish from them:

   ```shell
   $ make kb-batch KB=pages STEP=fetch
   $ make kb-context KB=pages KB_ARGS="--batch"
   ```

`fetch` prints the tokens that the jobs used. The usage report of the step counts on-demand calls only.

## What does it cost?

The cost grows with the number of sections times the length of their pages, because the prompt of each section carries its page. Caching the page across sections removes most of that on demand, and batch halves the rest. Measured on four corpora, from 737 to 27,922 chunks, Bedrock billed $128.24 once for all of the curation, and the code set of Anthropic cost $1.92 for 737 sections, about $0.0026 per section. The figures are in the [performance workbook](performance-workbook#what-does-curation-cost).

Embedding the contexts costs more than embedding short tags, because a context is about 50 words where a tag is a few. With bge-small, it made the embedding 31% slower. Run `--dry-run` first, and multiply the number of sections by the cost per section of the workbook, to know the order of magnitude before you start.

## What gain can you expect?

A context written for each section helped on every corpus that we measured. The gains in Pass@20 on the context-dependent questions, with the default static model, MiniLM and bge-small, were +0.088, +0.071 and +0.074 on engineering pages, up to +0.147 on contracts, and up to +0.242 on SEC filings. With the default static model on the two public corpora, the gain did not survive the correction for multiple tests. The full table, with its intervals, is in the [performance workbook](performance-workbook#how-much-do-tags-improve-retrieval). The commands that reproduce it on public corpora are in the [reproduction procedure](reproduce-tagged-retrieval-procedure). The contexts of Anthropic's code set and of LegalBench-RAG are published as packs, so that you can check the result with no model call.

Compared with the first layer, a context costs model calls and 17% to 21% more time to embed with the default static model. The result for you depends on your pages. Hence the need to measure with your own questions.

## How to move tags written to the front matter?

A knowledge base tagged before sidematter files existed holds `retrieval`, `sections` and `crc` in the front matter of its pages. While they stay there, they win over any new value in a sidematter file. Move them once:

```shell
$ make kb-sidematter KB=pages KB_ARGS="--dry-run"
$ make kb-sidematter KB=pages
```

For each page, the three keys go into its sidematter file and leave the front matter. Every other key and the body stay as written, and a page that holds no such key is not touched. If a sidematter file already exists, then the keys are merged into it. A key path that holds a different value in both files is a collision: the script reports it, leaves that page unchanged, and exits with a non-zero status. `KB_ARGS="--reverse"` moves the keys back into the front matter. When you move or rename a page, move its sidematter file with it, for example with `git mv` on both. Pages curated before the key was renamed keep their values under `llm`. Running `kb-tags` with `STEP=apply` and `--write-to frontmatter` again moves the fields that it wrote there, from its cache, with no model call.

## Option: derive page tags

Tags written by people come first, and projected metadata comes second. A model can also derive page-level tags where pages have little front matter, such as a product, a tool or a jurisdiction. We report this option as not helping on our pages: the two fields kept on the engineering pages changed Pass@20 by -0.002 to +0.002 with two embedders, by -0.023 with the third, and added nothing on top of the context. Try it only if your pages lack names that your searchers use, and measure it.

```shell
$ make kb-tags KB=pages STEP=discover
$ make kb-tags KB=pages STEP=tag
$ make kb-tags KB=pages STEP=apply KB_ARGS="--keep framework_or_tool language_or_runtime"
```

`discover` shows the model a sample of pages, stratified by folder and length, and the dev questions, and writes the proposed fields to `WORK/schema.json`. `tag` tags every page twice, the second time with the fields in reverse order, drops the fields whose two passes agree on under 80% of pages, and writes `WORK/review.yaml`: 30 pages per field for you to mark `correct` yes or no. `tag` skips pages whose `crc` is current and that already have a `retrieval` block. `apply` writes the fields that you keep under `retrieval` of the sidematter file, with the `crc`. For a PDF file, `kb-tags` reads the text of its first pages and a middle sample, up to the same character limit as a Markdown page.

Agreement shows that a tag is consistent, and precision shows that it is right. Neither shows that the tag helps. Choose which fields to keep on the dev split, with the [evaluation procedure](evaluate-retrieval-procedure#step-5-measure-the-variants), and not on how plausible they look.

## Follow-up

- [Evaluate retrieval on your own queries](evaluate-retrieval-procedure): measure each step before you keep it.
- [Project tags in embeddings](project-tags-in-embeddings-procedure): the first layer, and the `tags` report.
- [Inspect a knowledge base](inspect-knowledge-base-procedure): check the tags, their values and the prefix.
- [Tagged retrieval workbook](tagged-retrieval-workbook): the concepts and the published work.
- [Performance workbook](performance-workbook): the measured gains and costs.
- [Reproduce the tagged benchmark](reproduce-tagged-retrieval-procedure): the same results on public corpora.
- [Issue #65](https://github.com/bernard357/duckdb-vectors/issues/65): the method and its pre-registration.
