# Code corpus

Sample source files for code-chunking evaluation, one per language: Python,
Go, Java, TypeScript, Ruby, Rust, Kotlin, Swift and MATLAB. Each sample holds a
top-level function (or the language's nearest equivalent), a class with a
method, a nested function, and one function longer than the default text
chunker target.

These files are passive data. Nothing imports or executes them: they are read
as bytes by `scripts/spike_code_chunking.py` and by future chunker tests. Do not
turn them into runnable helpers, and do not fix their style: the samples are
deliberately plain.

The corpus is read with real suffixes because the chunker matches files by
suffix; keep the extension of each sample when adding a language.

It stays separate from `fixtures/repository`, which exercises the walk policy
(what is indexed), while this corpus exercises code chunking (how it is cut).
