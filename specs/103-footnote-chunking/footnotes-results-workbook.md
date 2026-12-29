# Footnotes results

> This page records measurements. It is not required reading: you can use the package without it.

These runs measured the `footnotes: attach` trailer of the chunker. [Issue #108](https://github.com/bernard357/duckdb-vectors/issues/108) removed it: `annotate` now writes the notes of each section to the sidematter, and `suffix.fields` projects them after the chunk text.

The results of issue #103, which tests the [footnotes option](https://bernard357.github.io/duckdb-vectors/chunkers-reference#footnotes) of the Markdown chunker: `keep` leaves each footnote where it is written, `attach` appends it to every chunk that calls it. Both are measured with and without the contextual tags of `annotate`, with the [evaluation procedure](https://bernard357.github.io/duckdb-vectors/evaluate-retrieval-procedure).

## Which book is measured?

*Homo sapiens var. hortus* by Stéphane Champely, version 3.0.2, in French: 268,000 words and 665 footnotes, most of them grouped at the end of level-4 and level-5 sections. `scripts/benchmark_footnotes_corpus.py` splits it into 23 chapter pages. The book is licensed CC BY-NC-SA 4.0, so pages, questions and results stay outside the repository, next to the book; the [benchmark data notes](https://github.com/bernard357/duckdb-vectors/blob/main/fixtures/benchmarks/README.md) record the source.

Both manifests use `chunking.max_depth: 5`, the embedder `minishlab/potion-multilingual-128M`, and Claude Haiku 4.5 on Bedrock for questions, judgements and contexts. `keep` cuts 1,166 chunks and `attach` 1,093, since sections made only of notes are no longer indexed. The note cap stays at its default of 60 words: other caps were not measured.

## How were the questions made?

From `keep` chunks, 400 local, 150 contextual and 150 footnote questions were written, in the language of their passage; 528 were kept after the copy filter. A footnote question is written from a passage that calls a note and from the text of the note, so that its answer needs both. It is valid when the judge grades the calling passage and the whole note, read together, 1 or more.

The split assigns whole pages. The first split put 72 questions in dev, too few to iterate, so before any test result it was frozen again with a dev share of 0.35; seeds 1 to 8 were tried for a balance of the three strata, and seed 7 was kept (digest `16d0a5385adf2172`, 180 dev and 348 test questions). The questions and the split were then copied to `attach` with `import-questions --from`, and pooled and judged again.

One person graded 147 passages of the `keep` audit, over 57 questions. On golden or not, which is what Pass@k uses, Cohen's κ between the person and the judge is 0.705, above the 0.6 bar of the procedure:

| Stratum | Passages | κ, golden or not | κ, 0 to 2 | Questions valid |
| --- | --- | --- | --- | --- |
| Local | 56 | 0.646 | 0.647 | 20 of 20 |
| Contextual | 47 | 0.829 | 0.856 | 18 of 19 |
| Footnote | 43 | 0.627 | 0.504 | 17 of 18 |
| All | 146 | 0.705 | 0.669 | 55 of 57 |

The judge is more lenient than the person: it made golden 12 passages that the person graded 0, and missed 9 that the person graded 1 or 2. It never graded 2 a passage that the person graded lower. One passage of the sheet was pooled out when the footnote questions were repaired, so the judge has no grade for it and it is not counted. The `attach` judgements were not audited: they use the same judge and prompt.

## Does attaching footnotes improve retrieval?

A little, everywhere except on contextual questions, and not enough to pass the correction for 16 tests. Pass@10 on the test split, `attach` minus `keep`, on the 330 questions valid in both, with the 95% paired bootstrap interval:

| Tags | Search | All (330) | Local (199) | Contextual (55) | Footnote (76) |
| --- | --- | --- | --- | --- | --- |
| none | vector | +0.023 [+0.001, +0.045] | +0.031 [+0.003, +0.059] | -0.029 [-0.070, +0.009] | +0.040 [-0.012, +0.093] |
| none | hybrid | +0.021 [-0.002, +0.044] | +0.017 [-0.013, +0.048] | -0.006 [-0.055, +0.041] | +0.050 [+0.005, +0.100] |
| context | vector | +0.025 [+0.004, +0.046] | +0.024 [+0.003, +0.047] | +0.004 [-0.048, +0.061] | +0.041 [-0.015, +0.100] |
| context | hybrid | +0.022 [+0.003, +0.043] | +0.026 [+0.001, +0.052] | -0.019 [-0.059, +0.019] | +0.043 [-0.003, +0.093] |

The baseline is high in hybrid search: 0.743 for `keep` and 0.764 for `attach`, all questions, no tags. Thirteen of the 16 differences are positive, and the largest is on footnote questions in hybrid search, +0.050. With Holm over the 16 tests, the smallest adjusted p-value is 0.29, so no single gain is established. The dev split, with 173 shared questions, pointed the same way with no interval above zero.

## Do contextual tags help on this book?

No. They cost 0.030 to 0.034 of Pass@10 in hybrid search, all questions, with either chunking, and do not help any stratum:

| Chunking | Search | All | Local | Contextual | Footnote |
| --- | --- | --- | --- | --- | --- |
| keep | vector | -0.017 [-0.049, +0.016] | -0.002 [-0.042, +0.039] | -0.020 [-0.087, +0.043] | -0.054 [-0.131, +0.022] |
| keep | hybrid | -0.034 [-0.062, -0.007] | -0.046 [-0.084, -0.008] | -0.019 [-0.056, +0.018] | -0.016 [-0.077, +0.042] |
| attach | vector | -0.019 [-0.052, +0.016] | -0.013 [-0.060, +0.032] | +0.024 [-0.050, +0.100] | -0.065 [-0.135, +0.003] |
| attach | hybrid | -0.030 [-0.058, -0.003] | -0.036 [-0.074, +0.002] | -0.025 [-0.065, +0.013] | -0.022 [-0.080, +0.038] |

The contexts are in English: Anthropic's header prompt is kept word for word and does not set a language, and at least 324 of the 360 contexts open with "This chunk" or a similar English phrase. An English context adds words that a French question does not use, which lengthens the chunk in the keyword index without matching anything. A context written in the language of the page may behave differently; it was not measured.

## Do projected annotations help on this book?

No. Issue #110 scored four projections of the same book once on the test split, each against the index without it: the section context before the text, the breadcrumbs before it, and the notes and the topics after it. A person chose the four on the dev split before this run. Pass@10, hybrid search, on the 337 test questions of the reference set `92a5108879726846`, with Holm over the four tests of each embedder:

| Scenario | potion-256 | mpnet-768 |
| --- | --- | --- |
| Baseline Pass@10 | 0.735 | 0.607 |
| Context, before | -0.034 [-0.062, -0.007] | -0.090 [-0.129, -0.051], counted |
| Breadcrumbs, before | -0.006 [-0.021, +0.008] | -0.011 [-0.037, +0.014] |
| Notes, after | -0.011 [-0.025, +0.003] | +0.009 [-0.012, +0.031] |
| Topics, after | -0.006 [-0.016, +0.004] | -0.003 [-0.023, +0.018] |

Only the English contexts with mpnet survive the correction, as a loss. Notes and topics show no effect with either embedder, and their intervals rule out a gain above +0.031. The topics are the 26 of the curated `.topics.yaml`, which 317 of the 360 sections carry. These questions were scored on test before, by the footnote runs above, so this run is a second family of tests on the same split, not a fresh one. The result files are in the work folder, under `annotations/results/annotations-*-test/`.

## What did the benchmark cost?

About $40 of Claude Haiku 4.5, at $1 per million input tokens and $5 per million output tokens:

| Step | Calls | Cost |
| --- | --- | --- |
| Questions, three strata | ~500 | ~$1 (estimate, not logged) |
| Judge `keep`, two runs | ~16,000 | ~$20 (first run stopped by an error, estimated) |
| Judge footnote questions together | 238 | $0.38 |
| Contexts, 360 sections | 360 | $2.48 |
| Judge `attach`, two runs | ~11,250 | ~$14 (first run stopped by the daily quota, estimated) |
| Retrieval runs | 0 | $0 |

`import-questions --from` now copies the judge cache, so a second chunking pays only for the passages that it changes: about 6,250 of the 15,836 passages of `attach`.

## Next steps

- [Chunkers reference](https://bernard357.github.io/duckdb-vectors/chunkers-reference#footnotes): the `footnotes` option and the note cap.
- [Evaluation procedure](https://bernard357.github.io/duckdb-vectors/evaluate-retrieval-procedure): the protocol behind these numbers, including the comparison of two chunkings.
- [Chunking results](../11-chunking-pipeline/chunking-results-workbook.md): other chunking strategies, measured on the same book.
- [Tagged retrieval results](../64-tagged-retrieval/tagged-retrieval-results-workbook.md): contextual tags on English corpora.
