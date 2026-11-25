---
description: "Tackle any task with structured reasoning, up-to-date docs, and persistent memory. Automatically discovers and loads all relevant skills, instructions, and agents before executing. Use for research, debugging, architecture, analysis, tax prep, or any complex multi-step work."
agent: "agent"
tools:
  - sequentialthinking/*
  - memory/*
  - upstash/context7/*
  - fetch
  - search
  - read
  - edit
  - web
  - agent/runSubagent
  - github/*
---

# Deep Work — MCP-Enhanced Task Execution

Execute the following task using structured reasoning, current documentation, persistent memory, and context-aware resource discovery. Always run the Discover step first — load the right skills, instructions, and agents before planning or executing.

## Task

${task:Describe what you need — research, debug, build, analyze, review, etc.}

## Workflow

### 0. Discover

Analyze the task and load all relevant context before doing anything else.

**Skills** — read `.github/skills/<name>/SKILL.md` for each skill relevant to the task:

| Skill | Load When |
|---|---|
| `schedule-c-2025-expenses` | Tax categorization, IRS line mapping, expense analysis, vendor → Schedule C line |
| `schedule-c-debug` | CSV pipeline errors, HTML report validation, math verification, regenerating reports |
| `tax-accountant-businesses` | Business tax workflow, bookkeeping close, quarterly review, filing prep |
| `doublecheck` | Verifying AI-generated output, fact-checking tax figures, claim sourcing |
| `security-review` | Security audit, secrets/PII detection, OWASP scan, dependency vulnerabilities |
| `pytest-coverage` | Running pytest, discovering missing coverage, driving coverage to 100% |
| `create-readme` | Generating or updating README documentation |

**Instruction files** — scan `.github/instructions/` for `*.instructions.md` files whose `applyTo` glob matches any file you will read or modify. Load every match as a **mandatory constraint**:

| File | Applies To |
|---|---|
| `html-report.instructions.md` | `**/*.html` — inline styles, two-scenario model, accessible markup |

**Agents** — if the task is squarely within a specialist's domain, prefer delegating via `agent/runSubagent` rather than doing the work inline:

| Agent | Domain — Delegate When |
|---|---|
| `gem-reviewer` | Security review, OWASP, secrets/PII detection, PRD compliance |
| `doublecheck` | AI output verification, sourcing claims, hallucination detection |
| `blueprint-mode` | Structured multi-step implementation requiring strict correctness |
| `debug` | Systematic bug diagnosis — reproduce → root cause → fix → verify |
| `specification` | Generating spec documents for new or existing functionality |
| `task-planner` | Complex multi-phase work needing `.copilot-tracking/` plan files |
| `context7` | Any question requiring current library/framework API documentation |
| `principal-software-engineer` | Architecture decisions, code quality review, technical debt |
| `critical-thinking` | Challenging assumptions, questioning approach before committing |
| `custom-agent-foundry` | Designing or creating new `.agent.md` files |

**MCP Tools** — identify which tools the task actually needs:

| Tool | Use For |
|---|---|
| `sequentialthinking` | Multi-step reasoning, ambiguous problems, branching decisions |
| `memory` | Recalling prior decisions; persisting key findings after completion |
| `upstash/context7` | Library/framework/SDK API docs — always prefer over training knowledge |
| `fetch` | URLs, release notes, IRS publications, external specs |
| `web` | Searches not covered by Context7 or memory |
| `search` / `read` | Exploring and reading workspace files |
| `edit` | Modifying files (follow any loaded instruction constraints) |
| `github/*` | GitHub issues, PRs, repos, commits |
| `agent/runSubagent` | Delegating to a specialist agent listed above |

---

### 1. Recall

Search memory (`memory`) for any prior findings, decisions, or context related to this task. Surface relevant entities, observations, and relations before starting new work.

### 2. Plan

Use sequential thinking (`sequentialthinking`) to decompose the task:
- Break the problem into concrete steps
- Identify what information is missing
- Flag assumptions that need validation
- Note which skills, instruction files, and agents were loaded in Discover — plan to apply them
- Revise the plan as new information emerges

### 3. Research

When the task involves a library, framework, API, SDK, or tool:
- Resolve the library ID via Context7 (`upstash/context7`), then fetch current documentation
- Prefer official docs over training knowledge — versions and APIs change
- Use `fetch` for IRS publications, release notes, or any spec not covered by Context7

### 4. Execute

Carry out each step from the plan. After each major step:
- Apply all constraints from loaded instruction files — these are non-negotiable
- Validate the result before moving on
- Revisit the sequential thinking plan — add, revise, or branch as needed
- Run the `doublecheck` skill on any AI-generated tax figures or IRS line totals before treating them as final
- If blocked, document what's blocking and try an alternative approach

### 5. Persist

After completing the task, save key findings to memory:
- Create or update entities for important concepts, decisions, or patterns
- Add observations to existing entities when extending prior knowledge
- Create relations between connected entities
- **Do not store ephemeral details** — only insights worth recalling in future sessions

## Constraints

- **Discover first** — always run step 0 before recall; load skills and instructions before planning
- **Instruction files are mandatory** — any loaded `*.instructions.md` must be followed without exception
- **Do not guess library APIs** — look them up via Context7 or `fetch`
- **Verify financial figures** — use `doublecheck` on any tax calculations, IRS line totals, or scenario comparisons
- **Delegate when appropriate** — use `agent/runSubagent` for specialist tasks rather than doing them inline
- **Show reasoning** — use sequential thinking for ambiguous or multi-path decisions
- If the task is trivial (one-step, no ambiguity), skip to execution — don't over-orchestrate
