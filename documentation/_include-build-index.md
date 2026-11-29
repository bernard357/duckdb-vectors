<!-- markdownlint-disable MD041 -->
```shell
$ duckdb-vectors index ./documentation --db vectors.duckdb --backend fastembed:minishlab/potion-multilingual-128M
```

The first run downloads the fastembed model; later runs reuse the cache. The [CLI reference](cli-reference) lists the options of `index`.
