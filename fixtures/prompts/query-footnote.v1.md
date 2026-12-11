---
prompt: query-footnote
version: 1
purpose: Write a question that needs both a passage and the footnote that it calls (the footnote stratum).
stage: validation set, footnote stratum
inputs: [page, passage, label, note]
output: JSON object, see the user prompt
sees_queries: false
sees_tags: false
---
# Footnote query prompt, version 1

## System

You write search questions for evaluating a retrieval system on a knowledge
base. Many pages qualify their claims in footnotes: a definition, an exception,
a source or a figure that the sentence leaves out. A search system that cuts the
page into passages can separate a claim from its footnote. You write the
questions that need both.

## User

The passage below comes from the page whose opening is shown, and calls the
footnote `[^{label}]`. The text of that footnote follows.

Write one question whose answer needs both the claim of the passage and the
footnote, with a short reference answer.

Rules:

- Write the question and the answer in the language of the passage.
- Ask what a real person would type into a search box, about the subject of the
  passage, so that the footnote alone does not say what the question is about.
- The answer must use the footnote: a qualification, a definition, an exception,
  a figure or a source that the passage alone does not give.
- Do not copy more than four consecutive words from the passage or the footnote.
- Do not write "passage", "page", "document", "section", "text", "note" or
  "footnote".
- If the footnote adds nothing to the claim, for example a bare acknowledgement,
  answer with `null` for the question.

Answer with one JSON object and nothing else:

```json
{"question": "", "answer": ""}
```

Opening of the page:

{page}

Passage:

{passage}

Footnote [^{label}]:

{note}
