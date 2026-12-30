---
description: "Who signs the Windows package of duckdb-vectors, who approves a release, and what the program sends over the network."
---
# Code signing policy

This page says who signs the Windows package of `duckdb-vectors`, who approves a signature, and what the program sends over the network.

## State of the signature

No release is signed yet. We are preparing an application to [SignPath Foundation](https://signpath.org/), which signs open source projects for free. Until it is accepted, Windows shows an unknown publisher, and [Set up Windows machines, offline](setup-windows-offline-procedure#blocked) says what to do.

Once it is accepted, this line applies to the signed releases:

> Free code signing provided by [SignPath.io](https://signpath.io/), certificate by [SignPath Foundation](https://signpath.org/)

Windows then names SignPath Foundation as the publisher, and not the author of the project.

## What is signed

- The installer, `duckdb-vectors-YY.MM.DD.msi`, and the two programs that this project builds in it: `duckdb-vectors.exe` and `duckdb-vectors-app.exe`.
- Not the libraries of other projects that the package contains. They keep the signature of their own publisher, or none.

GitHub Actions builds the package from the public source, with [release-windows.yml](https://github.com/bernard357/duckdb-vectors/blob/main/.github/workflows/release-windows.yml). A file built on the computer of a developer is never signed.

## Team roles

| Role | What they do | Members |
| --- | --- | --- |
| Authors | Change the source code | [bernard357](https://github.com/bernard357) |
| Reviewers | Review each change proposed by someone who is not an author | [bernard357](https://github.com/bernard357) |
| Approvers | Approve each release to sign, by hand | [bernard357](https://github.com/bernard357) |

Each member uses multi-factor authentication on GitHub, and on SignPath once the project has an account there.

## Privacy

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.

The Windows package starts in offline mode, and carries its models. It uses the network only when you ask for it:

- __To download a model.__ `duckdb-vectors fetch-models`, or the first use of a missing model after you turn offline mode off, downloads files from [Hugging Face](https://huggingface.co/privacy). Your documents are not sent.
- __To serve other programs.__ `duckdb-vectors mcp --http` opens a port, on this machine only by default. Without `--http`, no port is opened.

ONNX Runtime, the library that runs the models, can send usage data to Microsoft. The package turns this off when it starts.

An agent that searches your documents sends the passages that it reads to its own language model. That depends on the agent and not on this program: read the privacy policy of your agent.

## Report a problem

If a signed file looks wrong, or does something that this page does not say, open an [issue](https://github.com/bernard357/duckdb-vectors/issues).
