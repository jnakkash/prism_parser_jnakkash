# Prism Parser repository instructions

## Consult project memory before every repository task

1. From the Git root, read [the project memory index](prism_parser-main/memories/repo/README.md). Do this before investigating, editing, or answering questions about this repository, including when resuming work in a new session.
2. Before any change or new feature, consult the Graphify knowledge base in `graphify-out/` at the Git root (`GRAPH_REPORT.md` for communities and hub nodes, `graph.json` for nodes and edges) and the docs: [file guide](prism_parser-main/docs/FILE_GUIDE.md), [architecture](prism_parser-main/memories/repo/architecture.md), [bot tool catalog](prism_parser-main/memories/repo/bot-tools.md), [README workflow](README.md#bot-workflow), [known issues](docs/debug/2026-11-24/KNOWN_ISSUES.md). Goal: full picture of how the parser bot works end to end, and which files, tools and entry points a change touches. Query with `graphify query "<task, subsystem or symbol>"`; use `graphify explain "<node>"` for one component, `graphify path "<A>" "<B>"` for a connection and `graphify affected "<node>"` for impact. If the graph is missing or stale, say so and read the source directly.
3. Read the relevant linked notes, then verify against the current checkout when graph coverage is incomplete, notes disagree, or code has changed. Treat historical deployment details and test results as dated evidence. For work under the app directory, also apply [its instructions](prism_parser-main/AGENTS.md).
4. After meaningful changes or verified findings, update the relevant memory with the affected files, result, and any unresolved issue. Refresh the graph from the Git root: `graphify update .` after code changes, a full semantic rebuild after documentation or report changes; record the commit in `graphify-out/BUILD_INFO.md`.

## Figure and Teams rules

Details: [plot design](prism_parser-main/docs/PLOT_DESIGN.md), [Teams capabilities](prism_parser-main/docs/MICROSOFT_TEAMS_CAPABILITIES.md), [downloads](prism_parser-main/docs/ARTIFACT_DOWNLOADS.md); skills `.claude/skills/scientific-visualization` and `.claude/skills/teams-adaptive-cards`.

1. Use the central theme (`prism_extractor/plotting/theme.py`, scoped `theme_context`); never hard-code colours or change global `rcParams`.
2. Every delivered figure goes through `export_figure_set` (`prism_extractor/plotting/export.py`), never a direct `savefig`.
3. One Adaptive Card per figure (`figure_cards.py`) with Save PNG and Save SVG; never a second download card for a figure that has one.
4. Card changes are in place: `update_activity` on the stored message id; long work runs after the invoke reply.
5. Preview features sit behind a flag in `config.DefaultConfig` (`ENABLE_FIGURE_CARD_ACTIONS`).
6. Verify every Microsoft Teams capability in the official docs before using it; record URL and date in the capabilities doc.
7. Scientific values (points, fits, ECx/ICx, groupings, CSV outputs) never change for a presentation change; prove it with the plot-data snapshot tests.
8. Playground testing: before a run post the numbered prompt list verbatim; after it report prompt then reply per turn; every run ends with the bot's `/export-chat`, and the HTML goes to the main checkout's `user_testing_logs/` (never committed). See [playground replay](prism_parser-main/devTools/playground_replay/README.md).

## Reply style

Use the caveman plugin in ultracave mode for every prompt. If a session starts in another mode, switch with `/caveman:ultracave`. Agents without the plugin follow the same rules: answer first, no filler, and keep code, commands, paths, errors, numbers and negations exact.

Understand-Anything is retired for this repository (2026-11-24); `.ua/` is a dated snapshot at `63b5ad2`, do not query or refresh it. The Graphify snapshot of 2026-11-22 in [docs/archive/graphify](docs/archive/graphify/README.md) is superseded by the live graph in `graphify-out/`. Use whatever model the user selected for the session and do the work in the main session: the custom subagents in `.claude/agents/` are off for now (see CLAUDE.md).
