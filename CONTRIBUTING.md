# Contributing to duckdb-vectors

Thanks for considering a contribution. `duckdb-vectors` grows through small,
focused improvements, and new contributors are genuinely welcome — whether you
fix a typo, add an embedding backend, or sharpen the docs.

This page helps you decide whether a change fits before you dive in. The full
developer reference — prerequisites, setup, the Makefile workflow, testing, and
the detailed conventions — lives in the
[developer workbook](documentation/developer-workbook.md).

## Does your change fit?

`duckdb-vectors` is intentionally small, and the best contributions keep it
that way: one clear thing, done well, with a test and a line of docs. A change
fits when it respects the project's shape:

- __Do one thing well.__ This is a retrieval building block — store, index,
  search. Generation, prompting, and LLM orchestration belong in the harness,
  not here.
- __Boring, composable technology.__ Prefer the standard library and DuckDB's
  own features over new dependencies; heavy ones belong behind an optional
  extra.
- __Framework-agnostic.__ No hard dependency on a specific agent framework.
- __Read-mostly and fast.__ The serving path opens read-only and answers in
  tens of milliseconds.

## Good first contributions

You do not need to understand the whole codebase to help:

- __Add an embedding backend__ — the registry is the main extension point.
- __Add a chunker__ — for a document format not covered well yet.
- __Improve the docs__ — clarify a page or add a worked example.
- __Share a ranking recipe__ — a neat injectable `vector_sql` / `text_sql`.
- __Report a rough edge__ — a clear issue with a minimal reproduction.

The [developer workbook](documentation/developer-workbook.md) explains how to do
each of these, how to set up your environment (`make setup`), and how to run the
checks (`make lint`, `make test`) before you open a pull request. The same
`Makefile` runs on Linux, macOS and Windows; on Windows, run it from Git Bash.
If you are unsure where to start, open an issue describing what you want to do.

## Promote a release
Spreading the word is a maintainer task, and the copy-paste material lives in the [communication kit](https://bernard357.github.io/duckdb-vectors/communication-kit). This section holds the submission mechanics and the registry of venues.

Work a venue in three steps:

1. Pick a venue from the table below. If it is already `complete`, pick another one.
2. __candidate → on-going.__ Read the venue's current submission rules at its link, because they drift. Prepare the submission from the catalog fields of the kit, then open a pull request that records the venue as `on-going` in this table, with the submission URL.
3. __on-going → complete.__ Once the venue accepts the entry, verify by loading the public listing, not by trusting the merge: the entry resolves and its links work. Then mark the venue `complete` here.

Mechanics per kind of venue:

- __Official MCP registry.__ The server manifest is authored at the repository root: [`server.json`](server.json), with name `io.github.bernard357/duckdb-vectors` and a PyPI package with the `mcp` stdio runtime. Re-validate it against the current `$schema`, because the schema version drifts. The `release-pypi` workflow publishes it each time a `v*` tag is pushed. To verify an entry, or to publish by hand when the workflow fails, follow the [release procedure](https://bernard357.github.io/duckdb-vectors/release-mcp-procedure).
- __Docker MCP Catalog.__ Fork [docker/mcp-registry](https://github.com/docker/mcp-registry), add the server definition, and open a pull request. Every submission gets a Docker-team review before merge. On approval, Docker builds, signs and publishes the image.
- __Awesome-lists and framework directories.__ Open a pull request that adds one annotated link.

Keep the table honest: mark a venue `complete` only once its public listing is live and verified.

| Venue | Type | Status |
| --- | --- | --- |
| [PyPI](https://pypi.org/) | Package metadata | [complete](https://pypi.org/project/duckdb-vectors/) |
| [Official MCP registry](https://registry.modelcontextprotocol.io/) | MCP server catalog | [complete](https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.bernard357/duckdb-vectors) |
| [Docker MCP Catalog](https://github.com/docker/mcp-registry) | MCP server catalog | candidate |
| [awesome-mcp-servers](https://github.com/punkpeye/awesome-mcp-servers) | Curated awesome-list | candidate |
| [awesome-rag](https://github.com/coree/awesome-rag) | Curated awesome-list | candidate |
| [LangChain integrations](https://docs.langchain.com/oss/python/integrations/providers/overview) | Agent-framework tool directory | [complete](https://docs.langchain.com/oss/python/integrations/vectorstores) |
| [LlamaIndex integrations](https://llamahub.ai/) | Agent-framework tool directory | candidate |

Add any other venue you believe is worth the effort.

## Release the TypeScript SDK

A `v*` tag publishes the Python package and the npm package of `typescript/`, in the same version: `v261223` gives `261223.0.0` ([`scripts/npm_version.py`](scripts/npm_version.py)). `typescript/package.json` stays at `0.0.0`. The [`release-npm`](.github/workflows/release-npm.yml) workflow checks the SDK in Chrome with the default model, on Linux and Windows, then publishes the package that it checked. It holds no token: npm trusts the workflow through the identity of GitHub. Run it by hand to check a branch without a publication, with `chromium firefox webkit` to check other browsers.

The first time, npm needs a package before it can trust a workflow:

1. Remove the note "Not on npm yet" from the [guide](documentation/typescript-sdk-guide.md) and from [`typescript/README.md`](typescript/README.md).
2. Create an npm account with two-factor authentication, and run `npm login`.
3. Run `make setup-typescript build-typescript`, then `npm publish ./typescript`. This version `0.0.0` only reserves the name.
4. In the settings of the package on npm, add a trusted publisher: GitHub Actions, `bernard357/duckdb-vectors`, workflow `release-npm.yml`, environment `npm`, with the right to run `npm publish`.
5. Push the tag of the release within two days. npm forgets a trusted publisher that has published nothing by then.

To update DuckDB-Wasm, change its exact version in `typescript/package.json` and run `npm install` in `typescript/`. The new version has to read the files of the `duckdb` version of `uv.lock`. Compare its licence with `typescript/licenses/duckdb-wasm.txt`, then run `make lint-typescript test-typescript` and `make test-browsers`.

## License

By contributing, you agree that your contributions are licensed under the
[MIT License](LICENSE) that covers this project.
