---
sidebar_label: Refresh and retire documents
description: "Replace, correct, retire and erase documents, schedule the refresh, and avoid the mistakes that empty an index or leave old text in it."
---
# Refresh and retire documents

A knowledge base that nobody refreshes gives old answers with confidence. This procedure replaces a document, retires one, erases one for good, and runs the refresh on a schedule. We ran every command on a sample folder, on macOS.

## What do you need?

- A folder of documents that is the source of truth, and its database, made with the [build procedure](build-knowledge-base-procedure).
- The same embedding model as before. Keep it in the [manifest](settings-reference), so that no command can forget it.

## Step 1: replace or correct a document

Change the file in the folder, then run the same command as the first time:

```shell
$ duckdb-vectors index
```

The report says what happened. Here, one document out of three was corrected:

```text
"chunks": 3, "embedded": 1, "reused": 2, "written": 1, "pruned": 0
```

Only the passages that changed are embedded again. Keep the name of the file when you publish a new version: links and citations use it. If you rename the file, the search follows, and nothing is embedded again, but old citations point to a name that no longer exists. If the page has a [sidematter file](tags-reference#where-can-tags-live-besides-the-front-matter), rename it too.

## Step 2: retire a document

You have two choices.

__Remove it from the search.__ Delete the file, move it out of the folder, or put it in a sub-folder that the [manifest](settings-reference) ignores, then index again. `pruned` counts the passages that left the index. To remove the last document, add `--allow-empty`.

```yaml
indexing:
  ignore: ["archive/", "drafts/"]
```

These patterns add to the shipped list. The report of `index` names the files left out, with the reason, under `skipped_files`.

A document that `index` cannot read, because it is damaged or because its sub-folder is not accessible, is not retired: its passages stay in the index as they were. The report names it under `skipped_files`, with the reason `unreadable`. The same holds for one damaged message in a mail archive: the other messages are refreshed, and the report names the archive.

__Keep it, and mark it.__ When people still ask what the rule was in 2019, keep the page and say so in its front matter:

```yaml
---
status: retired
---
```

Then ask for the current pages only, from Python here, or with the [filters](filters-reference) of the MCP tools:

```python
hits = store.query("daily allowance", filter={"status": "current"})
```

A page with no `status` does not match this filter, so give a status to every page. An agent does not filter by itself: write the rule in its instructions.

## Step 3: erase a document for good

__Removing a document from the index does not erase its text from the file.__ DuckDB marks the space as free, and the old words can stay in it. In our test, a deleted text was gone from the tables and from the search, and still readable in the bytes of the file, even after `CHECKPOINT` and `VACUUM`.

When the text must disappear, for example after a request to erase personal data, build a new file and replace the old one:

```shell
$ duckdb-vectors index --database new.duckdb
$ mv new.duckdb vectors.duckdb
```

Then look for the other copies: the images and backups that hold the old file, and the `work` folder of the manifest, `.duckdb-vectors` by default, which keeps the answers of the models about your pages.

The same two commands are the safest way to publish a large change: the old file answers until the new one is ready. On Windows, stop the server before you replace the file, since Windows does not replace a file that is open.

## Step 4: schedule the refresh

__Check that the folder is there first.__ If the folder does not exist, or holds nothing to index, for example because a network drive is not connected, `index` stops with an error and keeps the index. A marker file also catches the wrong folder, or one that is only partly there. Put it in the folder, and check it:

```shell
$ touch ~/knowledge/pages/.knowledge-base
```

```bash
#!/bin/sh
# refresh.sh
set -eu
PAGES="$HOME/knowledge/pages"
DATABASE="$HOME/knowledge/vectors.duckdb"

test -e "$PAGES/.knowledge-base" || { echo "$PAGES is not available" >&2; exit 1; }
duckdb-vectors index "$PAGES" --database "$DATABASE"
```

In our test, the script stopped with an error when the folder was away, and the index kept its documents.

Then run the script from the scheduler that you already have:

| Where | How |
| --- | --- |
| Linux, macOS | `cron`, for example `0 6 * * 1-5 $HOME/knowledge/refresh.sh`. Give the full path of `duckdb-vectors` if `cron` does not find it |
| Windows | Task Scheduler, with the same check in a PowerShell script |
| Documents in git | A job of your CI, on each change of the main branch, that publishes the file or the image |
| An editor or an agent on your machine | No schedule: `duckdb-vectors mcp --index FOLDER` indexes when it starts, and the agent can [ask for a refresh](mcp-reference#refresh-the-index-from-the-agent) |

We have run the script by hand, not under each scheduler. A refresh and a search can run at the same time: they take turns on the file. A run with no change [takes about a second](performance-workbook#what-does-a-restart-cost).

If the documents are on a slow network share, they are read 16 at a time. Lower `--workers` if other people feel it.

## Step 5: check what is in the index

```shell
$ duckdb-vectors status --documents
```

Compare the list with the folder. Search for a sentence of the new version, then for a sentence of the old one, which must not come back.

## Who decides that a document is out of date?

Not the tool: it knows that a file changed, and not that a rule did. Give each page an owner and a review date in its front matter, and list the pages to review with [SQL](check-knowledge-base-with-sql-procedure):

```sql
SELECT DISTINCT locator, json_extract_string(metadata, '$.owner') AS owner
FROM kb_chunks
WHERE json_extract_string(metadata, '$.review_by') < '2027-01-01';
```

## Next steps

- [Keep confidential content apart](confidential-content-procedure): who can read what.
- [Bring content from SharePoint or Confluence](import-wiki-content-procedure): fill the folder.
- [Run in production](production-workbook#can-i-run-several-replicas): replicas, and files in images.
