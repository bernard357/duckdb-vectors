# MCP server image: one stdio process, no index baked in.
#
# Glama builds this file to introspect the server: initialize and tools/list
# open no database, so the image starts with no index. An agent mounts or copies
# its DuckDB index and points the server at it:
#   docker build -t duckdb-vectors-mcp .
#   docker run --rm -i -v "$PWD/vectors.duckdb:/data/vectors.duckdb" \
#     -e DUCKDB_VECTORS_DATABASE=/data/vectors.duckdb duckdb-vectors-mcp

FROM python:3.12-slim

WORKDIR /app

# The PDF chunker of the base install runs OCR through OpenCV, which needs
# these system libraries; the slim image lacks them.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libxcb1 libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md CHANGES.md LICENSE ./
COPY src/ ./src/
COPY fixtures/sql/ ./fixtures/sql/
COPY fixtures/prompts/ ./fixtures/prompts/

# The build context carries no .git, so hatch-vcs cannot read the tag: give it
# a placeholder version. The MCP server only reports it at initialize.
ENV SETUPTOOLS_SCM_PRETEND_VERSION=0.0.0
RUN pip install --no-cache-dir .

ENTRYPOINT ["duckdb-vectors", "mcp"]
