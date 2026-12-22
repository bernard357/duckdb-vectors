---
sidebar_label: Handle several languages
description: "Search documents in several languages: which model to use, how to mark the language, and what to do when the question and the document do not share one."
---
# Handle several languages

Your documents are in several languages, or your users do not ask in the language of the documents. The default model reads many languages, so you can start with no setting. This procedure tells you what to expect, and what to do when it is not enough.

## What can you expect?

- __Question and document in the same language:__ it works, by meaning and by keyword.
- __Question in one language, document in another:__ the meaning can match, and the keywords cannot. Do not rely on it.

A small test shows the difference. We wrote five short pages, each in English, French and German, and asked five questions in each language, with the default model. The figures count the questions whose right page came first, when the search was limited to one language:

| Question in | English pages | French pages | German pages |
| --- | --- | --- | --- |
| English | 4 of 5 | 2 of 5 | 3 of 5 |
| French | 3 of 5 | 4 of 5 | 4 of 5 |
| German | 3 of 5 | 3 of 5 | 5 of 5 |

That is 13 of 15 within a language, and 18 of 30 across languages. With no limit, the first result was always in the language of the question. Fifteen questions show a direction, not a measure.

## What do you need?

- The language of each document.
- Ten real questions per language, with the document that should answer each one.

## Step 1: choose the model

Keep the default, `local:minishlab/potion-multilingual-128M`, unless your test in step 4 fails. Avoid the models made for English, such as `bge-small-en`. The [embedders reference](embedders-reference#which-model-and-dimension-should-i-choose) lists the multilingual ones. A larger model may do better across languages. We have not measured it.

The keyword search needs no setting: it matches words as they are written, in any language that separates words with spaces. It does not know that "congé" and "congés" are the same word. Chinese, Japanese and Thai do not separate words, so expect little from the keyword search there. We have not tested them.

## Step 2: mark the language of each page

Write it in the front matter, with the same short codes everywhere:

```yaml
---
lang: fr
---
```

The front matter exists in Markdown pages only. For PDF files, write the same line in a [sidematter file](tags-reference#where-can-tags-live-besides-the-front-matter). For other formats, use one folder per language, and filter on the folder.

Then index as usual, in one database for all the languages:

```shell
$ duckdb-vectors index pages --database knowledge.duckdb
```

## Step 3: search the right language

When the same document exists in several languages, limit the search to one, or the results repeat themselves:

```python
hits = store.query("combien de jours de congés", filter={"lang": "fr"})
```

With the MCP tools, the [filter](mcp-reference#the-shared-filters-object) is `{"lang": {"eq": "fr"}}`, or `{"document.locator": {"prefix": "file://fr/"}}` for a folder.

When a document exists in one language only, __let the agent translate the question__, and search in the language of the documents. A language model does it well, and the search is then within one language, by meaning and by keyword. Write it in the instructions of the agent:

```text
The knowledge base is in English and French. Search in the language of the
question first. If the passages do not answer, translate the question into the
other language and search again. Answer in the language of the user, and cite
the original page.
```

## Step 4: check each language

Ask your ten questions per language, and note whether the right document is in the first five results. Do it for each pair of languages that your users really mix. If one pair fails, use the translation of step 3 before you change the model.

## Should models write contexts in the language of the page?

Yes, if you use them at all. On a French book, contexts written in English made the search worse. [Your own prompt](generate-contextual-tags-procedure#how-to-write-your-own-prompt) can ask for the language of the page.

## Next steps

- [Embedders](embedders-reference): the multilingual models, their size and their speed.
- [Troubleshoot wrong passages](troubleshoot-retrieval-procedure): when the language is not the cause.
- [Measure a change](evaluate-retrieval-procedure): compare two models on more questions.
