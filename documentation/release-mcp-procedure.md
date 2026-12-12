---
description: "How a release publishes the MCP server to the official registry, with OIDC authentication, verification and a manual fallback."
---
# Release the MCP server

The `duckdb-vectors` MCP server is published to the official MCP registry by the `release-pypi` workflow, in its `publish-mcp` job, each time a `v*` tag is pushed. The manifest `server.json` carries the release version twice, for the server and for the PyPI package entry, and the tag is the only source of truth: `scripts/update_server_json.py` stamps it. This page covers what the job does, how it authenticates, and how to verify or replay a publish.

## Step 1: Ship the ownership marker

The registry verifies that the PyPI package belongs to the server name it publishes. For a PyPI package, the README of the released distribution must contain `mcp-name: io.github.bernard357/duckdb-vectors`, which `README.md` carries as an HTML comment at the end of the file. A change to the marker only reaches the registry once it is in a published release, so a README edit requires a release before the registry accepts a publish.

## Step 2: Push the release tag

Create and push the `vYYMMDD` tag as the release procedure describes. The tag triggers `.github/workflows/release-pypi.yml`: the `build-and-publish` job publishes the wheel and the sdist to PyPI, then the `publish-mcp` job runs with `needs: build-and-publish`.

## Step 3: Let the workflow stamp and publish

The `publish-mcp` job derives `VERSION=${GITHUB_REF_NAME#v}`, stamps `server.json` with `python3 scripts/update_server_json.py --version "$VERSION"`, asserts the result with `--check --version "$VERSION"`, polls `https://pypi.org/pypi/duckdb-vectors/$VERSION/json` until PyPI serves the release, authenticates with `./mcp-publisher login github-oidc`, and runs `./mcp-publisher publish`. It rewrites the manifest in the runner only: nothing is committed back, so the tag never moves and branch protection is untouched.

## Step 4: Know the authentication fallback

OIDC needs `permissions: id-token: write` and no secret. If the registry deployment stops accepting OIDC, create a `MCP_GITHUB_TOKEN` environment secret (a classic token with `read:org`, or a fine-grained token with Members read-only), store it on a protected environment rather than a plain repository secret, and replace the login step with `./mcp-publisher login github --token "$MCP_GITHUB_TOKEN"`.

## Step 5: Verify the registry entry

Query the registry API from a shell:

```shell
$ curl "https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.bernard357/duckdb-vectors"
```

The JSON response should name `io.github.bernard357/duckdb-vectors` and the released version. Record the listing, with its URL, in the [communication kit](communication-kit).

## Step 6: Replay a publish by hand

When the workflow failed after PyPI succeeded, install `mcp-publisher` (Homebrew, or the release tarball), then run the same steps locally:

```shell
$ python3 scripts/update_server_json.py --version 261212
$ ./mcp-publisher login github
$ ./mcp-publisher publish
```

Do not push a test tag to exercise the job: a tag also publishes to PyPI.

## Next steps

- [Communication kit](communication-kit): the pitch and the live listings.
- [MCP reference](mcp-reference): what the server exposes.
- [server.json](https://github.com/bernard357/duckdb-vectors/blob/main/server.json): the manifest the job publishes.
- [MCP registry documentation](https://github.com/modelcontextprotocol/registry): the publisher CLI and the registry API.
