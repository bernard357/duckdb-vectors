"""Optional adapters to agent frameworks.

Each module imports its framework at module load, so the base package keeps
its dependencies: install the matching extra, such as
``duckdb-vectors[langchain]``, before importing an adapter.
"""
