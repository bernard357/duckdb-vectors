help:
	@echo "Common commands:"
	@echo "$$ make setup     - Check prerequisites, create the venv, install tooling"
	@echo "$$ make lint      - Run Ruff, TypeScript, skills, Markdown, and Dockerfile lint checks"
	@echo "$$ make test      - Run the pytest suite and the TypeScript tests"
	@echo "$$ make test-browsers - Search in real browsers with the default model"
	@echo "$$ make test-desktop - Search in a packaged Electron application"
	@echo "$$ make test-wip  - Run only the tests marked wip"
	@echo "$$ make record-agents - Run the journeys with Claude Code and record them"
	@echo "$$ make coverage  - Run tests with coverage and write the HTML report"
	@echo "$$ make serve-coverage - Serve the HTML coverage report in a browser"
	@echo "$$ make prune     - Report dead-code candidates with vulture (advisory)"
	@echo "$$ make format    - Format Python code with Ruff"
	@echo "$$ make build     - Build the wheel and sdist with uv"
	@echo "$$ make server-json - Stamp server.json with the version of the latest tag"
	@echo "$$ make check-server-json - Check that server.json versions agree"
	@echo "$$ make bench-tagged - Run the tagged retrieval benchmark (downloads data)"
	@echo "$$ make clean     - Remove build artifacts and caches"
	@echo "$$ make ping-docker    - End-to-end ping: offline RAG container"
	@echo "$$ make ping-lambda    - End-to-end ping: deploy and invoke on AWS Lambda"
	@echo "$$ make ping-agentcore - End-to-end ping: deploy and invoke on Bedrock AgentCore"
	@echo "$$ make ping-windows-ec2 - Check the Windows MSI on an offline EC2 instance"
	@echo "$$ make lint-documentation - Check the documentation structure, budgets, surfaces and llms.txt"
	@echo "$$ make lint-skills - Validate the agent skills of skills/"
	@echo "$$ make converge   - Assess a feature's spec, code and docs, and write convergence.md"
	@echo "$$ make assess-skos   - Propose the SKOS scheme of documentation/ (never overwrites)"
	@echo "$$ make assess-topics - Propose the topics of documentation/ (never overwrites)"
	@echo "$$ make lint-skos     - Check the curated SKOS scheme of documentation/"
	@echo "$$ make lint-topics   - Check the curated topics of documentation/"
	@echo "$$ make serve-documentation - Serve the VitePress documentation site locally"
	@echo "$$ make build-documentation - Build the VitePress documentation site"
	@echo "$$ make check-quickstart - Run the code blocks of the quickstart tutorial"
	@echo "$$ make push      - Rebase onto main and push commits to git remote"
	@echo " ... and you have access to git, uv, ruff and pytest directly as well."

# bash on every system: Git Bash on Windows, so find, command -v and /dev/null
# behave the same on Linux, macOS and Windows
SHELL := bash
# combine lines of each target
.ONESHELL:
# stop at the first command that fails: with one shell for a whole recipe, its
# status would be the one of the last command, and a lint error could be hidden
.SHELLFLAGS := -ec
# ensure child processes get variables set in this Makefile
.EXPORT_ALL_VARIABLES:

# venv tools run through `uv run`, which finds them in .venv/bin or
# .venv/Scripts; no sync, so a target never changes the environment
export UV_NO_SYNC := 1

# default embeddings model for the CLI and examples
# "local:<model>" uses fastembed (minimum viable setup); "huggingface:<repo>"
# loads any Hugging Face ONNX repo; "bedrock:titan" embeds in the cloud;
# "hashing" is a deterministic, dependency-free fixture for tests only
DUCKDB_VECTORS_EMBEDDINGS ?= local:minishlab/potion-multilingual-128M
# default DuckDB database path
DUCKDB_VECTORS_DATABASE ?= vectors.duckdb
# default Python path for imports
PYTHONPATH ?= .
# source locations for static analysis
PYTHON_PATHS := src/ tests/ scripts/ skills/
# markdown files for static analysis; patterns in double quotes, which Windows
# keeps when GNU make runs $(shell) there, where single quotes are lost
MARKDOWN_FILES := README.md CONTRIBUTING.md AGENTS.md typescript/README.md $(shell find scripts -name "*.md") $(shell find fixtures/prompts -name "*.v[0-9]*.md") $(shell find documentation -name "*.md") $(shell find specs -name "*.md" 2>/dev/null)
# Dockerfiles for static analysis
DOCKERFILES := $(shell find . -name "Dockerfile" -not -path "./.venv/*")

# Serve htmlcov/ over a local HTTP server and open it in the browser. HTTP (not
# file://) is required: coverage's per-file pages touch localStorage on load,
# which browsers forbid on a file:// origin — so a file:// report errors when
# you click into a file instead of showing the annotated source. Picks a free
# port on 127.0.0.1 and runs in the foreground; stop it with Ctrl-C. Kept as a
# define so the Python reads cleanly instead of being escaped into one shell
# line; `make serve-coverage` runs it via `python -c "$$SERVE_COVERAGE_PYSCRIPT"`.
define SERVE_COVERAGE_PYSCRIPT
import functools
import http.server
import webbrowser

handler = functools.partial(
    http.server.SimpleHTTPRequestHandler, directory="htmlcov"
)
server = http.server.HTTPServer(("127.0.0.1", 0), handler)
url = f"http://127.0.0.1:{server.server_address[1]}/index.html"
print(f"Coverage report: {url}  (Ctrl-C to stop)")
webbrowser.open(url)
server.serve_forever()
endef
export SERVE_COVERAGE_PYSCRIPT

setup: check-prerequisites setup-python setup-typescript setup-markdownlint setup-hadolint

check-prerequisites:
	@echo "Checking prerequisites (see CONTRIBUTING.md)..."
	@command -v uv >/dev/null || { echo "ERROR: uv not found — see https://docs.astral.sh/uv/ (it installs Python too)"; exit 1; }
	@command -v docker >/dev/null || echo "WARNING: docker not found — needed only for the example container agents"
	@command -v npm >/dev/null || echo "WARNING: npm not found — needed for typescript/ and setup-markdownlint"
	@command -v hadolint >/dev/null || echo "WARNING: hadolint not found — needed for lint-dockerfile; see https://github.com/hadolint/hadolint#install"

setup-python:
	@echo "Syncing the virtual environment with uv.lock..."
	uv sync --extra bedrock --extra dev $(if $(PYTHON_VERSION),--python $(PYTHON_VERSION),)

setup-typescript:
	@echo "Installing the packages of typescript/..."
	npm ci --prefix typescript

setup-browsers:
	@echo "Downloading the browsers of Playwright, about 300 MB..."
	# Playwright would also remove the older browsers of other projects.
	PLAYWRIGHT_SKIP_BROWSER_GC=1 npm exec --prefix typescript -- playwright-core install --only-shell chromium firefox webkit

setup-markdownlint:
	@command -v markdownlint >/dev/null && markdownlint --version || { \
		echo "Installing markdownlint-cli via npm..."; \
		npm install markdownlint-cli -g || { \
			echo "npm global install failed (often a permissions issue)."; \
			echo "Install markdownlint-cli yourself, e.g. 'npm install -g"; \
			echo "markdownlint-cli' with a user-writable npm prefix. Needed"; \
			echo "only for 'make lint-markdown'."; \
		}; \
	}

setup-hadolint:
	@command -v hadolint >/dev/null && hadolint --version || { \
		echo "hadolint not found. It has no pip/npm package; install it for"; \
		echo "your platform from https://github.com/hadolint/hadolint#install"; \
		echo "(binary release, Docker image 'hadolint/hadolint', or a native"; \
		echo "package). Needed only for 'make lint-dockerfile'."; \
	}

lint: lint-python lint-typescript lint-skills lint-markdown lint-documentation lint-skos lint-topics lint-dockerfile check-server-json

lint-python:
	@echo "Running Ruff linter..."
	uv run ruff check ${PYTHON_PATHS}
	@echo "Running Ruff format check..."
	uv run ruff format --check ${PYTHON_PATHS}
	@echo "Running mypy type check..."
	uv run mypy

lint-typescript:
	@echo "Checking the types of typescript/..."
	npm run --silent --prefix typescript lint

# `validate` fails on a broken skill; `list --check` only shows it, and exits with 0.
# The first run downloads the validator.
lint-skills:
	@echo "Validating the agent skills..."
	find skills -name SKILL.md | npx --yes @govcraft/agent-skills@0.6.0 validate -

print-markdown-files:
	@echo ${MARKDOWN_FILES}

lint-markdown:
	@echo "Validating Markdown files..."
	markdownlint ${MARKDOWN_FILES}

lint-documentation:
	@echo "Checking the documentation structure, surfaces and llms.txt..."
	uv run python scripts/docs_llms_txt.py --check
	uv run python scripts/docs_structure_check.py
	uv run python scripts/docs_surfaces_check.py
	uv run python scripts/docs_examples_check.py

converge:
	@echo "Assessing the spec, the code and the documentation of the active feature..."
	uv run python -m scripts.converge

VOCABULARY_PAGES = documentation

assess-skos:
	@echo "Proposing the SKOS scheme of $(VOCABULARY_PAGES)/..."
	uv run duckdb-vectors assess-skos $(VOCABULARY_PAGES) --name documentation

assess-topics:
	@echo "Proposing the topics of $(VOCABULARY_PAGES)/..."
	uv run duckdb-vectors assess-topics $(VOCABULARY_PAGES)

lint-skos:
	@echo "Checking the SKOS scheme of $(VOCABULARY_PAGES)/..."
	uv run duckdb-vectors assess-skos $(VOCABULARY_PAGES) --check > /dev/null

lint-topics:
	@echo "Checking the topics of $(VOCABULARY_PAGES)/..."
	uv run duckdb-vectors assess-topics $(VOCABULARY_PAGES) --check > /dev/null

lint-dockerfile:
	@echo "Validating Dockerfiles..."
	hadolint ${DOCKERFILES}

format:
	@echo "Formatting Python code with Ruff..."
	uv run ruff format ${PYTHON_PATHS}

test: test-python test-typescript

test-python:
	@echo "Running the Python tests..."
	uv run pytest -q -m "not model"

test-typescript:
	@echo "Running the TypeScript tests..."
	npm test --silent --prefix typescript

build-typescript:
	@echo "Building typescript/dist..."
	npm run --silent --prefix typescript build

# Search in real browsers with the default model, which is downloaded if needed.
# The browsers are those of Playwright (make setup-browsers), or the Chrome of this
# computer:
#   make test-browsers BROWSERS=chrome
BROWSERS ?= chromium firefox webkit

test-browsers: build-typescript conformance-set
	@echo "Searching in $(BROWSERS)..."
	npm run --silent --prefix typescript test-browsers -- --set $(CURDIR)/tmp/browsers/conformance $(BROWSERS)

# The same in a packaged application without network, from an unpacked archive of
# https://github.com/electron/electron/releases:
#   make test-desktop ELECTRON=tmp/electron
ELECTRON ?= tmp/electron

test-desktop: build-typescript conformance-set
	@echo "Searching in a packaged application..."
	npm run --silent --prefix typescript test-desktop -- --set $(CURDIR)/tmp/browsers/conformance --electron "$(abspath $(ELECTRON))"

conformance-set:
	@echo "Building the conformance set with the default model..."
	uv run python -m scripts.make_conformance_set --output tmp/browsers/conformance

test-wip:
	@echo "Running the tests marked wip..."
	@status=0; uv run pytest -q -m "wip and not model" || status=$$?; \
	if [ $$status -eq 5 ]; then echo "No test is marked wip"; exit 0; fi; exit $$status

# Run the journeys of features/ with Claude Code and save its runs for `make test`.
# Needs the `claude` command, signed in; about 1 USD. One scenario only:
# make record-agents RECORD_ARGS="-k approved"
RECORD_ARGS ?=
record-agents:
	@echo "Running the journeys with Claude Code..."
	uv run pytest -q -o addopts= --agent-record=all tests/test_features_agent_journeys.py $(RECORD_ARGS)

# Tagged retrieval benchmark. Pass options through BENCH_ARGS, for example
# make bench-tagged BENCH_ARGS="--dataset ragmate --conditions baseline"
BENCH_ARGS ?=
bench-tagged:
	@echo "Running the tagged retrieval benchmark..."
	uv run python -m scripts.benchmark_tagged $(BENCH_ARGS)

coverage:
	@echo "Running tests with coverage..."
	uv run pytest --cov=src/duckdb_vectors --cov-branch --cov-report=html --cov-report=term-missing
	@echo "HTML report written to htmlcov/ — run 'make serve-coverage' to view it in a browser."

# Serve the generated htmlcov/ report (see SERVE_COVERAGE_PYSCRIPT above).
serve-coverage:
	@test -f htmlcov/index.html || { echo "No htmlcov/index.html — run 'make coverage' first."; exit 1; }
	@uv run python -c "$$SERVE_COVERAGE_PYSCRIPT"

stat-code:
	@echo "Counting lines..."
	uvx pygount --folders-to-skip "[...],node_modules,dist" --format=summary .agents .claude .specify documentation features fixtures history scripts specs src tests typescript Makefile .bandit *.cfg *.ini *.json *.js *.md *.py *.toml *.txt VERSION

prune:
	@echo "Scanning for dead-code candidates with vulture (advisory)..."
	@uv run vulture || true

build:
	@echo "Building wheel and sdist..."
	uv build

# The MCP manifest carries the release version twice: for the server and for
# each package entry. The tag is the source of truth, so stamp, never type.
server-json:
	@echo "Stamping server.json with the latest tag..."
	uv run python -m scripts.update_server_json

check-server-json:
	@echo "Checking server.json versions..."
	uv run python -m scripts.update_server_json --check

# End-to-end ping tests. Each runs a shell snippet from scripts/ (ping_*.sh) that
# builds a search agent from documentation/, runs the fixed query, and pipes
# the result to the shared Python validator. The AWS pings create real,
# billable resources and leave them running; use AWS_PROFILE to select the
# account. `uv run` puts the venv on PATH so the snippets' `python` is the
# project's.

ping-docker:
	uv run bash scripts/ping_docker.sh

ping-lambda:
	uv run bash scripts/ping_lambda.sh

ping-agentcore:
	uv run bash scripts/ping_agentcore.sh

# Check the Windows MSI on a disposable EC2 instance with no internet access
# (#118). It creates billable resources for about 20 minutes and removes them,
# after a failure too. Pass MODEL, the Bedrock model that Pi uses, PI_ONLY=1
# to check Pi alone, without an MSI, and OLD_RUNTIME, a folder with an old
# msvcp140.dll from --fetch-old-runtime, to inject it as an endpoint agent does.
MSI ?= $(firstword $(wildcard tmp/duckdb-vectors-*.msi))
REGION ?= eu-west-1
MODEL ?=
PI ?= tmp/pi-bundle
PI_ONLY ?=
OLD_RUNTIME ?=
ping-windows-ec2:
	uv run python -m scripts.validate_windows_ec2 \
		$(if $(PI_ONLY),--pi-only,--msi "$(MSI)") \
		--region "$(REGION)" --bedrock-model "$(MODEL)" --pi-bundle "$(PI)" \
		$(if $(OLD_RUNTIME),--old-runtime "$(OLD_RUNTIME)")

# Documentation site (VitePress). Node-only targets, namespaced to avoid any
# collision with the Python toolbox above. The site sources live in
# documentation/ and build to documentation/.vitepress/dist.
setup-documentation:
	@echo "Installing documentation site dependencies..."
	npm ci

serve-documentation:
	@echo "Serving the documentation site locally..."
	npm run dev

build-documentation:
	@echo "Building the documentation site..."
	uv run python scripts/docs_surfaces_check.py --write
	uv run python scripts/docs_llms_txt.py
	uv run duckdb-vectors config --schema > documentation/public/manifest.schema.json
	npm run build
	uv run python scripts/docs_link_check.py

check-quickstart:
	@echo "Running the quickstart tutorial..."
	uv run python scripts/docs_quickstart_check.py
preview-documentation:
	@echo "Previewing the built documentation site..."
	npm run preview

rebase:
	git pull --rebase origin main

push: rebase
	git push

clean:
	@echo "Removing documentation site build output and cache..."
	rm -rf documentation/.vitepress/dist documentation/.vitepress/cache
	@echo "Removing build artifacts and caches..."
	rm -rf dist build typescript/dist *.egg-info src/*.egg-info *.out
	rm -rf .ruff_cache .pytest_cache
	@echo "Removing coverage artifacts..."
	rm -rf htmlcov .coverage
	find . -type d -name __pycache__ -prune -exec rm -rf {} +

