<!-- markdownlint-disable MD041 -->
```shell
$ duckdb-vectors index ./documentation --database vectors.duckdb --embeddings local:minishlab/potion-multilingual-128M
```

The first run downloads the fastembed model; later runs reuse the cache. The [CLI reference](cli-reference) lists the options of `index`.
