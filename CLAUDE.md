Project rules in [AGENTS.md](AGENTS.md) (memory index, reply style) apply first. This file adds the development workflow. Figure and Teams card work also follows the "Figure and Teams rules" in AGENTS.md and the local skills in `.claude/skills/`.

# Graphify + Superpowers Development Workflow

## Objective

Use the Graphify knowledge graph as the primary repository knowledge and dependency-discovery system, and Superpowers as the structured software development framework.

Do not repeatedly scan the entire repository when valid indexed information is available.

## Phase 1 — Repository Context Retrieval

Before brainstorming, planning, debugging, or modifying code:

1. Locate the Graphify knowledge base in `graphify-out/` at the Git root: `graph.json` (nodes and edges), `GRAPH_REPORT.md` (communities, hub nodes, surprising connections), `graph.html` (interactive view).
2. Check whether the graph corresponds to the current Git revision (`graphify-out/BUILD_INFO.md` records the commit; `graphify check-update .` reports pending re-extraction).
3. Retrieve the architecture and modules relevant to the request. Read `graphify-out/GRAPH_REPORT.md` first, then query:
   - `graphify query "<question>"` for a subsystem, symbol, bug or report.
   - `graphify explain "<node>"` for one component and its neighbours.
   - `graphify path "<A>" "<B>"` for how two things connect.
   - `graphify affected "<node>"` for what a change would touch.
   - `graphify god-nodes` for the architectural hubs.
4. Identify existing reusable functions, classes, interfaces, and utilities.
5. Retrieve callers, callees, imports, dependencies, and relevant tests.
6. Read the actual source files for important findings.
7. Identify missing or outdated graph information.

The graph also covers documentation, test and review reports and the known-issues list (`docs/debug/`), so a query about a bug or a failing prompt returns the report as well as the code.

Use targeted source inspection when the graph is incomplete. Do not treat graph information as authoritative when it conflicts with the current source code.

## Phase 2 — Superpowers Brainstorming

Invoke `superpowers:brainstorming`.

Use the Graphify context to:

- Understand how the feature fits into the existing architecture.
- Identify functionality that should be reused.
- Evaluate alternative implementation approaches.
- Identify possible breaking changes.
- Minimize unnecessary code modifications.
- Define proposed acceptance criteria.

Present the design for approval.

Do not implement application code during brainstorming.

## Phase 3 — Superpowers Implementation Planning

After design approval, invoke `superpowers:writing-plans`.

Each planned task should identify:

- Existing functions and modules involved.
- Files to create or modify.
- Dependencies and callers potentially affected.
- Functions or logic that can be reused.
- Unit and integration tests required.
- Acceptance criteria.
- Regression risks.

Use Graphify (`graphify affected`, `graphify path`) for targeted dependency and impact analysis before finalizing the plan.

Stop and request explicit plan approval before implementation.

## Phase 4 — Implementation

After plan approval, execute the plan in the current session with `superpowers:executing-plans` (see "Model and agents" below).

For each task:

1. Retrieve task-specific context from Graphify.
2. Inspect the relevant current source code.
3. Follow test-driven development.
4. Prefer reusing existing implementations.
5. Preserve compatibility with unrelated functionality.
6. Execute relevant tests.
7. Review changes against the approved plan.

## Phase 5 — Verification

After implementation:

1. Identify modified symbols and their consumers.
2. Check dependency impact using Graphify.
3. Execute relevant unit and integration tests.
4. Verify public interfaces and output compatibility.
5. Review implementation against the approved design.
6. Document unresolved risks.

## Phase 6 — Knowledge Graph Synchronization

After successful verification:

1. Detect changed, created, moved, and deleted files.
2. Refresh the graph with its real update mechanism, from the Git root:
   - `graphify update .` after code changes (AST only, no model call).
   - A full semantic rebuild (the `/graphify` skill, or `graphify extract . --force`) after documentation, report or large structural changes.
3. Update `graphify-out/BUILD_INFO.md` with the commit the graph was built at.
4. Update architecture documentation when necessary.
5. Record important architectural decisions.

Do not claim that the graph was updated unless the Graphify command actually succeeded.

## Efficiency Rules

- Reuse valid indexed repository context.
- Prefer targeted graph queries over full rescans.
- Fetch only the context needed for each task.
- Do not preload the entire graph into context; `graph.json` is large, query it.
- Revalidate stale or uncertain information against source code.
- Preserve the two mandatory approval gates: design approval and plan approval.
- Keep the graph local and do not transmit or publish it to external services unless explicitly authorized.

Understand-Anything is retired for this repository. Do not query or refresh `.ua/`; it stays in the tree as a dated snapshot (graph at `63b5ad2`).

# Model and agents

- **Model:** use whatever model and effort the user has selected for the session. Do not ask for a model switch, do not warn that the session runs on a "cheaper" model, and do not pass a `model` override on any tool call.
- **Subagents are off for now.** Do not dispatch the custom agents in `.claude/agents/` or any other implementer, reviewer or validator subagent. Do the analysis, implementation, review and scientific validation in the main session.
- Because subagents are off, execute plans with `superpowers:executing-plans` (inline), not `superpowers:subagent-driven-development`.
- The exception is a subagent the user asks for in their own words in the current conversation, or one a user-invoked skill requires to run at all (for example the semantic-extraction step of a Graphify rebuild).
- The agent definitions in `.claude/agents/` stay in the repository unused, so this rule can be reversed later.

# Required Superpowers workflow

Invoke the installed skills in this order, as each applies:

1. `superpowers:brainstorming`
2. `superpowers:using-git-worktrees`
3. `superpowers:writing-plans`
4. `superpowers:executing-plans`
5. `superpowers:test-driven-development` (inside every implementation task)
6. `superpowers:systematic-debugging` (for any bug, failure or unexpected behavior)
7. `superpowers:requesting-code-review` (performed in the main session while subagents are off; say so in the report)
8. `superpowers:verification-before-completion`
9. `superpowers:finishing-a-development-branch`

Approval gates: obtain the user's approval of every substantial design and every implementation plan before implementation (the two gates above stay mandatory). After approval, execute autonomously; ask again only for a significant change of scope, an irreversible or destructive operation, a security-sensitive action, or a side effect outside the worktree such as a merge, push or publish. Small fixes use a proportionate workflow: no spec doc and no plan doc when a direct edit is cheaper. Never push, open a PR, merge or deploy without an explicit go-ahead.

Record every deviation from a plan as a `Ruling:` line in the Superpowers ledger (`.superpowers/sdd/<plan>/progress.md`, git-ignored). Minor findings are ledgered as deferred, never fixed silently.

# Verification and completion

Every implementation task: approved spec, task acceptance criteria, TDD, actual test execution, a review pass, correction of blocking findings, scientific validation where values are computed, then integration and regression verification (full suite from `prism_parser-main`: `python -m pytest`; note the known order dependence of `testing/test_chat_export.py::test_bot_exports_the_whole_chat_with_charts_and_tables` after `test_fit_parameters`, which passes alone).

Scientific work: any task that computes, transforms or reports scientific values gets a scientific validation pass after implementation and before final review. Never skip it. A self-review by the author is weaker than an independent one; state in the final report that the review and validation were done in the main session.

Report: work completed, files changed, tests run with commands and results, review findings, remaining risks. Claim completion only with verification evidence (`superpowers:verification-before-completion`). Persist approved designs in `docs/superpowers/specs/`, plans in `docs/superpowers/plans/`, decisions and progress in the repository memory (`prism_parser-main/memories/repo/`), following existing conventions. Known faults are tracked in `docs/debug/`.

Measure real cost only from real usage data (session usage or transcript); never present estimates as actuals.
