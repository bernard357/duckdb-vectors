# Feature Specification: Deployable Example Agents

**Feature Branch**: `7-deployable-examples`

**Created**: 2026-12-02 (retroactive retrofit)

**Status**: Complete — retrofitted (2026-12-02)

**Sources**: #7 (primary), #16, #24, #67; releases v261019 … v261119; `documentation/docker-agent-guide.md`, `documentation/containerized-agent-guide.md`, `documentation/aws-lambda-guide.md`, `documentation/aws-bedrock-agentcore-guide.md`, `documentation/agent-sandbox-kubernetes-guide.md`

## User Scenarios & Testing

### User Story 1 - Copy a runnable agent, not a snippet (Priority: P1)

Each deployment shape ships as a runnable folder under `src/<example>/` — `docker-rag-agent`, `lambda-rag-agent`, the AgentCore example — with its own Dockerfile/requirements and a guide; the README lists them as alternatives (#24, #67).

**Why this priority**: The proof that "frugal and embeddable" survives contact with real deployment targets.

**Independent Test**: `docker build` + run of `src/docker-rag-agent`, then its ping script answers a question over a mounted corpus.

**Acceptance Scenarios**:

1. **Given** a `python:3.12-slim` example image, **When** it builds after the PDF chunker joined the base install, **Then** OCR imports work because the build stages install `libxcb1`, `libgl1`, `libglib2.0-0` (#67 fix).
2. **Given** the guide's commands, **When** replayed verbatim, **Then** the container serves grounded answers.

---

### User Story 2 - End-to-end pings gate the promise (Priority: P2)

`scripts/ping_*.sh` exercise each example end to end (Docker, Lambda, AgentCore): deploy shape + real question + expected answer, in CI or on demand (#7).

**Why this priority**: Examples rot silently; pings make rot a build failure.

**Independent Test**: Run each ping against a fresh deploy; exit 0 with the answer in output.

---

### User Story 3 - Names match what they show (Priority: P3)

The Docker agent example/guide is the containerized-agent family (#16); cloud shapes (Lambda, AgentCore, Kubernetes sandbox) each carry one guide page.

**Why this priority**: Readers arrive by deployment target, not by internal history.

### Edge Cases

- Container data-volume limits and in-process vs HTTP MCP latency are documented constraints (developer workbook, #25).
- Lambda examples respect the cold-start/embedding budget stated in their guide.
- Examples consume public API only — if an example needs a private hook, that is an API bug.

## Requirements

### Functional Requirements

- **FR-001**: Every deployment shape MUST ship as a runnable folder under `src/`, unshipped by the wheel (#67).
- **FR-002**: Each example MUST have one guide page and one ping script (#7).
- **FR-003**: Example Dockerfiles (real and shown in guides) MUST install the OCR system libraries.

### Key Entities

- **Example agent**: folder under `src/<example>/` pairing code + Dockerfile + guide.
- **Ping**: end-to-end script asserting a grounded answer.

## Success Criteria

### Measurable Outcomes

- **SC-001**: All three deployment pings pass against fresh deploys in CI.
- **SC-002**: Guide commands replay without hand-editing (docs guards + pings).

## Assumptions

- Editor/MCP-session deployment is `32-agent-kb-recipes`; these are served agents.
- Performance claims cited in guides trace to `60-write-path-performance` measurements.
