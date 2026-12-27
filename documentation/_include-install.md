<!-- markdownlint-disable MD041 -->
The package is published on [PyPI](https://pypi.org/project/duckdb-vectors/). The `mcp` verb ships in the base package, with no extra to remember. With `uv`, or in a `requirements.txt`, use the same name. It needs Python 3.12, 3.13 or 3.14: `onnxruntime`, which computes the embeddings, has no release for Python 3.15 yet.

```shell
$ pip install duckdb-vectors             # install once, batteries included
```

The install brings the `duckdb-vectors` command. Run `duckdb-vectors --help` to list the verbs, and see the [CLI reference](cli-reference) for their options.
