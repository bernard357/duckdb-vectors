---
sidebar_label: Share a knowledge base safely
description: "Keep confidential documents apart, with one database per audience, then share a knowledge base with a team and check what you share."
---
# Share a knowledge base safely

You want colleagues to search your documents, and some documents are not for everyone. The rule is short: __one database per audience__. This procedure separates the content, checks the separation, and shares the file.

## Why not one database with a filter?

Because a filter is a preference, not a lock. The agent chooses its filters, and can leave them out. Whoever holds the file can open it with any DuckDB client and read every passage, since the file contains the full text. `duckdb-vectors` has no users and no access rights, and it does not encrypt the file.

Separate files use the rights that you already have: those of the folder, the drive or the image where each file is.

## What do you need?

- The list of your audiences, and for each document, who may read it. When you hesitate, put the document in the more restricted folder.
- One folder per audience, with the access rights of that audience.

## Step 1: separate the documents

Use folders side by side, and never one inside the other, since indexing reads the sub-folders:

```text
knowledge/
  staff/        everyone
  managers/     managers only
```

A document for both audiences goes to `staff`. Managers search both databases.

## Step 2: build one database per audience

```shell
$ duckdb-vectors index knowledge/staff --database staff.duckdb
$ duckdb-vectors index knowledge/managers --database managers.duckdb
```

Do not build the staff database by removing documents from a complete one. [The text of a removed document can stay in the file](refresh-documents-procedure#step-3-erase-a-document-for-good). Always start from a new file.

## Step 3: check before you share

List what the file contains, and search for what must not be there:

```shell
$ duckdb-vectors status --database staff.duckdb --documents
$ duckdb-vectors search "salary band" --database staff.duckdb --top-k 5
```

A search always returns something, so read the results: the question is not whether there are hits, but where they come from. In our test, the staff file returned only the staff page, and the bytes of the file did not contain the words of the managers' page.

Have a second person read the list of documents before the first distribution.

## Step 4: share the file

Give a copy, and make it read-only:

```shell
$ cp staff.duckdb /path/to/team/staff.duckdb
$ chmod 444 /path/to/team/staff.duckdb
```

Tell your colleagues three things:

- __Copy the file to your own machine__ before you search it. We have not tested a file opened by several machines over a network drive.
- __Use the same version__ of `duckdb-vectors` as the one that built the file. A read-only file cannot be adapted to a newer version.
- __Use the same model.__ A search with another embedding model is refused.

Each person then connects the file to their agent, as [Connect a coding agent](coding-agents-guide) shows. A colleague who may read both files declares two servers:

```json
{
  "mcpServers": {
    "staff-knowledge": {
      "command": "duckdb-vectors",
      "args": ["mcp", "--database", "/path/to/staff.duckdb"]
    },
    "managers-knowledge": {
      "command": "duckdb-vectors",
      "args": ["mcp", "--database", "/path/to/managers.duckdb"]
    }
  }
}
```

Other ways to share:

| Way | Good for | Take care |
| --- | --- | --- |
| The folder, in git or on a shared drive | Colleagues who also write. Each one indexes on their machine | The rights of the folder are the rights of the content |
| The file in a container image | An agent used by a team | Whoever can pull the image can read the documents |
| One server for all, over HTTP | Not supported alone | The server has [no authentication](production-workbook#who-can-access-the-index), and accepts local connections only |

## Step 5: replace the shared copy

A copy does not follow its original. Build again, check again, and send the new file with its date in the name, such as `staff-2026-12-22.duckdb`. You cannot take back a file that you have given, so share as if it were for good.

## Where else does the content go?

- __To the language model of the agent.__ Every passage found is sent to it. Check that its provider is allowed to receive this content.
- __To the model that writes contexts or test questions__, if you use one.
- __To the `work` folder__, which keeps the answers of these models. Protect it like the documents, and do not share it.

[Run in production](production-workbook#what-leaves-the-machine) has the complete list.

## Next steps

- [Refresh and retire documents](refresh-documents-procedure): keep each database current.
- [Connect a coding agent](coding-agents-guide): use the shared file.
- [Run in production](production-workbook#can-a-document-attack-my-agent): documents that you do not control.
