"""Helpers shared by the tests, the benchmarks and the scripts of the repository.

This package sits next to ``duckdb_vectors`` in ``src/`` so that the editable
install makes it importable everywhere, but it is not part of the published
wheel: nothing in ``duckdb_vectors`` may import it.

* :mod:`development.paths`: where fixtures and benchmark data live.
* :mod:`development.datasets`: loaders of the public benchmark datasets.
* :mod:`development.kb_testing`: a scripted model and a small validation set.
* :mod:`development.ping`: constants and checks of the end-to-end ping scripts.
"""
