---
sidebar_label: Bring content from SharePoint or Confluence
description: "Export a SharePoint library or a Confluence space to a folder, clean it, index it, and keep it up to date."
---
# Bring content from SharePoint or Confluence

`duckdb-vectors` reads folders. It has no connector, so the content of SharePoint or Confluence must first come to a folder on disk. This procedure shows how, what is lost on the way, and how to keep the folder current.

We ran steps 3 to 5 on a small folder with the structure of a Confluence HTML export. We have not run them on a real SharePoint or Confluence site. What this page says about the two products comes from their own documentation, read on 22 December 2026.

## What do you need?

- The right to read the content, and the agreement of its owner to copy it. __A copy loses the access rights of the original__: whoever reads the folder reads everything. If the site has restricted pages, read [Share a knowledge base safely](confidential-content-procedure) first.
- A short list of the libraries or spaces that matter. A whole site brings old drafts and meeting notes, which hide the good pages.

## Step 1: bring a SharePoint library to a folder

The simplest way is the OneDrive application, which keeps a library as a folder on your computer. Microsoft describes [two ways](https://support.microsoft.com/office/87a96948-4dd7-43e4-aca1-53f3e18bea9b): add a shortcut to the shared folder in your OneDrive, which it recommends, or use __Sync__ in the library.

By default, OneDrive can show files that are not on the disk. Right-click the folder and choose [__Always keep on this device__](https://support.microsoft.com/office/0e6860d3-d9f3-4971-b321-7092438fb38e), and wait for the end of the download, before you index.

On a server, a tool such as [rclone](https://rclone.org/onedrive/) copies a library from the command line. Your administrator has to allow it.

Word, Excel, PowerPoint and PDF files are read as they are. The pages of a SharePoint site are web pages rather than documents: save the ones that matter as PDF.

## Step 2: export a Confluence space

A space administrator [exports a space](https://support.atlassian.com/confluence-cloud/docs/export-content-to-word-pdf-html-and-xml/) from its settings, under __Export space__. Choose __HTML__: you get an archive with one file per page, and the attachments in folders. PDF gives a single file, with no page names to cite.

What Atlassian says about the HTML export:

- It holds only the content that you can see.
- Comments and blog posts are not included.
- Attachments are in `download/attachments/`, in one folder per page.

Unzip the archive in the folder of the knowledge base.

## Step 3: leave out what is not content

The export has a home page that lists the other pages, and it matches many questions without answering any. Ignore it, in the [manifest](settings-reference) at the root of the folder:

```yaml
version: 1
indexing:
  ignore: ["index.html"]
```

If the attachments are mostly pictures and old versions, add `"download/attachments/"`. Otherwise keep them: Word, Excel, PowerPoint and PDF files are indexed too.

## Step 4: index and check

```shell
$ duckdb-vectors index
$ duckdb-vectors sql "SELECT locator, title FROM kb_chunks LIMIT 20"
```

On our sample, a page gave these passages:

```text
file://Leave-policy_123.html | HR : Leave policy | Created by A, last modified on Mar 1, 2026
file://Leave-policy_123.html | Carry over        | Five days carry over to March. ...
```

Tables become Markdown tables. The menu above the page and the line about its author become small passages of their own. They do no harm in small numbers. If they come back in your results, convert the pages to Markdown and clean them, with the [transcoding procedure](transcode-to-markdown-procedure).

HTML pages take no front matter and no sidematter file. To filter by space, use one folder per space, and filter on the folder.

## Step 5: keep it current

- __OneDrive__ updates the folder by itself. [Schedule the refresh](refresh-documents-procedure#step-4-schedule-the-refresh) of the index, with its check for a missing folder.
- __Confluence__ exports are made by hand. Export again on a fixed date, __empty the folder, then unzip__, so that the pages deleted in Confluence leave the index too. Put the marker file of the refresh procedure back after that.

Note the date of the export where users can see it, for example in the instructions of the agent: "This content was exported on 22 December 2026".

## How do I link back to the original page?

A citation gives the name of the file, such as `Leave-policy_123.html`. Atlassian does not document the names of the files in the export, so check on yours whether they contain the page number. If they do, the agent can build the address of the page from it.

## Next steps

- [Refresh and retire documents](refresh-documents-procedure): schedule, replace, erase.
- [Share a knowledge base safely](confidential-content-procedure): before you give the copy to others.
- [Chunkers](chunkers-reference): how each format is read.
