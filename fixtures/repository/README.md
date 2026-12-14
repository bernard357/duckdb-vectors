# Fixture repository

Passive data for the repository-indexing tests of issue #141. It is never
executed: no script here is run, and the sources are read as text only.

With the default `indexing` rules, a walk of this folder indexes:

- `README.md`
- `.gitignore`, `src/.gitignore`
- `Dockerfile`
- `src/main.py`
- `src/util.rb`
- `src/keep.py`
- `matlab/analysis.m`
- `config/app.yaml`

and skips, by reason:

- `gitignored`: `generated/out.py`, `ignored.py`, `src/local_config.py`
- `ignored`: `vendor/lib/foo.js`
- `secret`: `credentials.txt`
- `too_large`: `assets/huge.txt`
- `binary`: `assets/image.txt`

`.env` and `keys/server.pem` are not claimed by the default text chunker, and
stay excluded as secrets when their suffixes are added to
`indexing.text_extensions`. `data/records.json` and `package-lock.json` are not
claimed either: add `.json` to `indexing.text_extensions` to index them.

`generated/`, `ignored.py`, `src/local_config.py`, `.env` and `*.pem` are
committed with `git add -f`: they exist to be ignored by the walk, or are fake
secret values, and they are fixture data only.
