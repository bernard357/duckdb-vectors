---
date: 2026-12-06 16:35
session: Inspect leftover branch claude/sad-greider-6f4086; user restated the branch workflow
tags: [git, spec-kit, claude-desktop, workflow]
status: open
lessons: [L1, L2, L3]
promoted_to: "#107"   # L1 promoted; L2 and L3 held
---

# Stay on the current branch; resync with `make rebase`

## Context
The user asked what was on `claude/sad-greider-6f4086`. It held no unique work and pointed to the v261130 release. Its worktree had no branch checked out and sat on a commit already in `main`. The user then stated how branches should be handled.

## Lessons

### L1 — Never switch or create branches; stay on the current one and resync with `make rebase` (promoted to #107)
- **Signal**: the user said "the creation of feature branches is heavy and detrimental to the quick progress. we are using trunk branches, with rapid rebase and push to it in sequence." They then corrected the first draft of this note: "the rule is not to stick to main. the rule is to not change current branch, and to stick to it. there is a 'make rebase' that can be used anytime to resynch with the branch that is the project trunk." The history shows several merge commits created only to land feature branches: `Merge branch '103-footnote-chunking'`, `Merge branch 'main' into 103-footnote-chunking`, `Merge pull request #106 from …/105-deep-headings`.
- **Root cause**: no steering rule describes the branch workflow, and the Makefile targets aren't mentioned in `AGENTS.md`. So the agent falls back on the usual GitHub habit of one branch and one PR per issue. Each branch then costs a merge, a catch-up merge, and later cleanup.
- **Next time**: the agent works on whatever branch is checked out when the session starts. It doesn't run `git checkout -b`, `git switch` or `git checkout <branch>`. To catch up with the trunk, it runs `make rebase` (currently `git pull --rebase origin main`) at any time. It runs `make push` to rebase and then push. A branch is created or switched only when the user asks.
- **Scope**: this repo, and the user's projects that have the same Makefile targets.
- **Confidence**: high, because the user stated it directly and then corrected it.
- **Severity**: major, since it adds rework and cleanup to every issue.
- **Candidate steering wording**: "Stay on the current branch: never create or switch branches unless asked. Run `make rebase` to resync with the trunk at any time, and `make push` to publish."

### L2 — Track Spec Kit features by folder, not by branch
- **Signal**: names like `103-…` and `105-…` follow Spec Kit's feature numbering, and that numbering ended up as branch names. The Spec Kit git extension is not installed here (`.specify/extensions.yml` lists only `agent-bdd`). `.specify/scripts/bash/common.sh` already finds the current feature through `.specify/feature.json` or the `SPECIFY_FEATURE_DIRECTORY` variable when there is no branch.
- **Root cause**: Spec Kit ties a feature to a branch by default, and nothing said to separate the two.
- **Next time**: the agent has a `/speckit.*` run set the feature folder (`specs/NNN-slug/`) and stay on the current branch. The user and the agent don't install the Spec Kit git extension.
- **Scope**: repos that use Spec Kit.
- **Confidence**: medium. Nobody has run a full feature this way yet; #100's remaining todo will be the first real test.
- **Severity**: major.
- **Candidate steering wording**: "Spec Kit features live in `specs/NNN-slug/` and are selected through `.specify/feature.json`. Never create a git branch for a feature."

### L3 — In a worktree session, keep the session's branch current with `make rebase` and push its commits to the trunk before ending
- **Signal**: a desktop-app worktree left behind a `claude/*` branch and a worktree with no branch checked out, and the user had to ask what was on it.
- **Root cause**: the app gives each session a worktree on its own branch, and that work is never merged back.
- **Next time**: the agent stays on the worktree's branch (L1) and runs `make rebase` regularly. Before ending, it pushes the session's commits to the trunk so nothing is left parked. The user can also start sessions without a worktree.
- **Scope**: Claude desktop sessions.
- **Confidence**: low. It depends on how the app's worktree setting works for this user, and on how pushing a session branch to the trunk should be done.
- **Severity**: minor.
- **Candidate steering wording**: "In a worktree, stay on its branch, run `make rebase` often, and push its commits to the trunk before ending."

## Prior lessons scored
| Source | Rule | Verdict | Note |
|---|---|---|---|
| (none) | — | — | No earlier notes, and `AGENTS.md` has no branching rule. That absence is the gap behind L1. |

## User disagreement (recorded)
The first draft of L1 said "work on `main` only, then `git pull --rebase` and `git push`". The user rejected that: the rule is to stay on the current branch, not on `main`, and to resync through the `make rebase` target rather than raw git commands. The draft had generalised from the one trunk name it saw, and it missed the Makefile target that already captures the workflow.

## What worked (keep doing)
- Before answering "what is on branch X", compare it both ways against `main` and check the worktree's own state. That answered the question in one pass.

## Open questions
- Does the first real `/speckit.*` feature (#100's remaining todo) run cleanly on the current branch with `.specify/feature.json` alone?
- For L3: when the current branch is a session branch, what does "push to the trunk" mean concretely: `git push origin HEAD:main` after `make rebase`, or something else?
