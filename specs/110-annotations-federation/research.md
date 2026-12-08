# Research: Retrieval annotations federation

The three inventories that issue #110 asks for before the design. They were written after the code, from the source tree, the result files and the results workbooks as they stand at the end of the issue, so they describe what was there to federate and what the new commands had to close.

## Where does each annotation come from?

An annotation is any value that a projection can put in front of a chunk or after it, with `prefix.fields` or `suffix.fields`. Every one of them ends in the metadata of the chunk, under a reserved key or a key that people wrote. The sidematter merge of `src/duckdb_vectors/chunkers/sidematter.py` and the moves of `src/duckdb_vectors/annotation/move_tags.py` carry the values; they produce none.

| Annotation | Input | Key | Producer | Model | Projection example |
| --- | --- | --- | --- | --- | --- |
| Native page tags | Front matter that people write | Any key, such as `product.name` | The author of the page | No | `product: $.product.name` |
| Title | Front matter `title`, else the first H1, else the file name; the document information of a PDF | `document.title` | Markdown and PDF chunkers, with `reserve` | No | `title: $.document.title` |
| Path | The path of the file under the indexed folder, without extension | `document.path` | Every chunker, in `chunkers/filesystem.py` | No | `path: $.document.path` |
| Breadcrumbs | The heading outline of `MarkdownChunker.outline` | `breadcrumbs`, in the section entry | `annotate`, in `annotation/sections.py` | No | `breadcrumbs: $.breadcrumbs` |
| Notes | The GFM footnotes that a section calls, found by `chunkers/footnotes.py` | `notes`, in the section entry | `annotate`, in `annotation/sections.py` | No | Suffix `notes: $.notes` |
| Model context | The whole page and one section, with Anthropic's prompt | `retrieval.context`, in the section entry, or under `pages.<n>` for a PDF | `annotate`, in `annotation/annotate.py` | Yes, `annotation.model` | `context: $.retrieval.context` |
| SKOS concepts ★ | The text of a section, and the scheme `.skos.ttl` | `skos.subject` in the sidematter; `skos.labels`, `skos.broader`, `skos.narrower` and `skos.related` at indexing | `annotate`, in `annotation/skos.py`, then `index`, in `indexer.resolve_concepts` | No | `concepts: $.skos.labels[*]`, and suffix `broader: $.skos.broader[*]` |
| Topics ★ | The text of a section, and the vocabulary `.topics.yaml`; or a page `topics` list in front matter | `topics` | `annotate`, in `annotation/topics.py`, or the author | No | `topics: $.topics[*]` |
| Fingerprint | The body of the page | `crc` | `annotate`, in `annotation/documents.py` | No | Never projected: `annotate --check` compares it |

★ The two methods that need a collection vocabulary before annotation. `annotate` matches each section against the labels of `.skos.ttl` or `.topics.yaml`, so the vocabulary must exist, and be curated, before the first run. Before #110, a scheme was written from memory with `init-skos`, and topics had no vocabulary at all. This is why the issue adds an assess phase: `assess-skos` and `assess-topics` read the pages first and propose a bounded vocabulary for a person to curate.

The `footnotes: attach` trailer of the Markdown chunker was the first form of the notes. It appended a `Notes:` block to the chunk text itself, so it was an annotation with no key. #108 replaced it with the `notes` key, which a projection can place before or after the text, or leave out.

## What has been measured, and what has not?

Every measured result of the three results workbooks and the two evaluation procedures, with its source. The engineering pages are private, so only their results are published. The results of `paraphrase-multilingual-MiniLM-L12-v2` are left out of the pages and of this table: the model reads 128 tokens, and it cut 55% to 99% of the chunks of each corpus before any tag was added.

| Result | Page | Corpora | Embedders | Split digest | Licence | Result files |
| --- | --- | --- | --- | --- | --- | --- |
| Section contexts, the registered test of issue #65 | `tagged-retrieval-results-workbook`, how much tags improve retrieval | Engineering pages; LegalBench-RAG; FinanceBench | potion-256, bge-small-384 | `b0389e706464bead`; `3a12ea0599e4425b`; `a67fb18cc0c6ca02` | Private; CC BY 4.0 and MIT; CC BY-NC 4.0 | `tmp/kb/<corpus>/results/test-fastembed_*.json`, conditions `context:*` |
| Comparison with Anthropic's report | `tagged-retrieval-results-workbook`, and `reproduce-tagged-retrieval-procedure`, step 2 | Anthropic's code set, 248 questions, all splits | potion-256, bge-small-384 | All questions | MIT | `tmp/kb/anthropic/results/bar-*.json` |
| Native page tags, alone and with the context | `tagged-retrieval-results-workbook`, what else the runs show | LegalBench-RAG; FinanceBench; code set | potion-256, bge-small-384 | As above, and `da768fde2106de04` | As above | `test-fastembed_*.json`, conditions `native:*` and `native+context:*` |
| Derived page tags | `tagged-retrieval-results-workbook`, which tags help | Engineering pages | potion-256, bge-small-384 | `b0389e706464bead` | Private | `tmp/kb/engineering-brain/results/test-fastembed_*.json`, conditions `derived:*`; dev selection in `dev-fields-potion.json` |
| Free tags: title, headings, path, front matter, context, and their sets, issue #75 | `metainformation-results-workbook`, and `metainformation-evaluation-procedure` | The four corpora | potion-256, bge-small-384 | The four digests above | As above | `tmp/kb/<corpus>/results/free-test-fastembed_*.json`, at commit `1674f3d` |
| Footnotes kept or attached, with and without contexts, issue #103 | `footnotes-results-workbook` | *Homo sapiens var. hortus* 3.0.2, in French | potion-256 | `16d0a5385adf2172` | CC BY-NC-SA 4.0 | `pot42/fixtures/questions/HSVH-3.0.2/{keep,attach}/results/test.json` |
| The annotation matrix of #110, development split only | None yet | *Homo sapiens var. hortus* 3.0.2 | potion-256 | `16d0a5385adf2172`, reference set `92a51088797268461ef0…` | CC BY-NC-SA 4.0 | `pot42/fixtures/questions/HSVH-3.0.2/annotations/results/annotations-*-dev/campaign.json` |

The two evaluation procedures produce no result of their own. `metainformation-evaluation-procedure` is the protocol behind the free tags, registered before the test splits were scored; `reproduce-tagged-retrieval-procedure` gives the commands and the expected output of the code set and LegalBench-RAG rows.

How each annotation stands against this table:

| Annotation | Measured? | Evidence |
| --- | --- | --- |
| Model context | Yes | The registered test: four of the six reported tests help, potion fails the correction on the two public corpora. It costs 0.030 to 0.034 on a French book with English contexts. |
| Title and path | Yes | The free tags, `T` and `P`: positive point estimates, counted on some corpora, no default. |
| Breadcrumbs | Through a proxy | The `section.headings` key held the same titles, measured as `H` in the free tags. |
| Native page tags | Yes | Help on FinanceBench and LegalBench-RAG, nothing on the code set. |
| Notes ★ | Not as a projection | The `attach` trailer of #103 gained a little, short of the correction. The projected suffix was scored on the development split of #110 only: no effect shown, and a counted loss as a prefix. |
| Topics ★ | No | Native page tags are the closest proxy. The development split of #110 shows no effect. |
| SKOS concepts ★ | No | No campaign has scored a SKOS projection, on any corpus. |

★ The methods with no test-split measurement. Their method pages say "not measured", and the issue keeps a todo open until a campaign scores them on a reference set that a person verified.

## What did a validation set and one scenario lack?

The gaps found in `src/duckdb_vectors/evaluation/validation.py`, `evaluate.py`, `metrics.py` and `support.py`, against what a portable reference set and a campaign need, and where #110 closed each one.

Between `validation.json` and a portable reference set:

| Gap in `validation.json` | Why it matters | Closed by |
| --- | --- | --- |
| It is the working file of one work folder: pools, cache keys and the log of every step | A third party needs the rated questions, not the state of our runs | `ReferenceSet` keeps the questions, the answers, the strata, the split and the graded evidence only |
| No licence and no provenance | Questions written from a corpus inherit its terms, and a reader must know who generated, judged and verified them | `licence` and `provenance`, with `generated_by`, `judged_by` and `verified_by` |
| No digest | Two runs cannot prove that they scored the same questions | A SHA-256 digest over the canonical fields, the corpus included, recorded in every `campaign.json` |
| `golden` holds chunk ids, and `grades` sits in a separate mapping | The evidence cannot be read or checked without the index | `Evidence`, with the chunk, the page, a quote and a grade from 0 to 2 |
| `valid` is true by default | An unrated question looks like a rated one | `valid` is unset until a person rates the question, and an unrated question is refused |
| Strata are free text, and nothing checks the IDs | A typo makes a new stratum, and a duplicate ID counts twice | Declared strata; an unknown stratum, a duplicate ID or a question with no golden evidence is refused |
| The split is a mapping plus a field per item | A re-split after a result breaks the comparison | `import-reference-set` and `export-reference-set` keep the frozen split as it is |

Between one scenario of `evaluate-retrieval` and a campaign:

| Gap in one run | Why it matters | Closed by |
| --- | --- | --- |
| Each run indexes and searches its own baseline | Ten scenarios cost ten baselines, and nothing proves that they are the same | `evaluate-campaign` indexes and searches the baseline once, and scores every scenario against it |
| No correction for multiple tests: a run reports each condition on its own, and the nine-test Holm of issue #65 lived in a script | Ten projections tried at once yield one lucky gain | One Holm correction across the scenarios of the campaign, with the adjusted p-values in `campaign.json` |
| Nothing checks that two manifests share `pages`, `work`, `embeddings`, `chunking` and `annotation` | Two runs on different chunks or models look comparable | The campaign refuses a divergent scenario before indexing, and names the key and both values |
| A result file records the git commit, the backend and the split digest, but not the manifest, the vocabulary or the reference set | A result cannot be traced to the projection and the questions that produced it | `campaign.json` records the reference-set digest, the digest of each scenario manifest and of the baseline, the digests of `.skos.ttl`, `.skos.yaml` and `.topics.yaml`, the prompt versions and the number of tests |
| Comparing two runs takes `compare-results` | The comparison is a second, manual step | The campaign writes one result file per scenario in the shape of `evaluate-retrieval`, so `compare-results` still reads them, and summarises them itself |

`metrics.py` needed no change: the paired bootstrap, the sign-flip test and the Holm functions were already there, and the campaign calls them.
