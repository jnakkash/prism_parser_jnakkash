# Prism Parser v3

Prism Parser extracts GraphPad Prism data and saved analysis results for Python, the command line, and Microsoft Teams. The v3 repository revision integrates multi-file inventory and merge, saved-curve lookup, and reviewed fit and aggregation workflows. The Python distribution `prism-parser` retains its independent version, `4.0.0`.

| Interface | What you can do |
| --- | --- |
| Python SDK | Read ZIP-based `.prism` projects into pandas tables, inspect saved analyses and result sheets, and create plots. |
| `prism` CLI | Inspect files, export wide and tidy CSVs, plot observations or saved fits, and merge projects for analysis. |
| Teams bot | Upload `.prism` files, run slash commands or ask in natural language, and receive expiring links to CSV, JSON, and PNG results. The Azure OpenAI agent has 28 registered tools. |

Start with the [application README](prism_parser-main/README.md) for examples and setup, or open the [file guide](prism_parser-main/docs/FILE_GUIDE.md) for every tracked path.

## What v3 adds

- **Inventory and merge** count tables, analyses, datasets and fits across selected files. Merge whole projects or selected tables into one long CSV with source filename, source-prefixed table key, and original sheet ID.
- **Saved-curve lookup** evaluates supported saved Hill fits by X, Y, or ECx, the concentration corresponding to a percentage of the fitted response range. Results appear in chat with fit identity, input transform and extrapolation.
- **Fit review** previews scoped fit IDs, grouping and exclusion proposals, and output choices. A direct `/confirm-analysis` approves the displayed decisions for the current revision. The analysis reuses saved fit parameters.
- **Review outputs** include raw XY, fitted overlays, parameters, saved result tables, molecule comparisons, and confirmed member aggregation. Charts are inline Seaborn/Matplotlib PNG images. Fit results (lookups, predictions, parameters, audits, aggregates, exclusion proposals and saved result sheets) are shown in chat only and are never saved as files on the server; raw observations and tables can still be downloaded as CSV.
- **Data table and plot across files** combine selected files into one long table (one row per measurement, with dataset IDs and ten `derived_*` fields such as molecule, donor and readout), accept corrections that persist per user, and plot it colored by molecule with linked saved fits in CompanyX colors. Grouping or coloring for a plot never needs confirmation, and the figure arrives inline in Teams with an honest `ok`/`partial`/`failed` status.

For command examples, output fields and review constraints, see [Teams workflows](prism_parser-main/README.md#teams-workflows) and the [bot tool catalog](prism_parser-main/memories/repo/bot-tools.md).

## Quick start

Use Python x.xx or newer. From a clean checkout, create and activate a virtual environment, then run these commands from the repository root for the SDK and CLI. Replace `experiment.prism` with the path to your own ZIP-based Prism file.

```powershell
cd prism_parser-main
python -m pip install -e ".[plot]"
prism info experiment.prism
```

For the bot, install the app requirements and copy the environment template. Keep the local SDK configuration in `.env` for connection manager initialization. Set your Azure OpenAI endpoint, key and deployment name there for natural-language requests.

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.sample .env
python app.py --local
```

From another terminal with Node.js, start Microsoft 365 Agents Playground.

```powershell
npx -y @microsoft/m365agentsplayground start --app-endpoint http://localhost:3978/api/messages
```

Place a synthetic ZIP-based file such as `experiment.prism` in the app's `testing/` directory. Open the Playground and try `/list` or `/inventory experiment.prism`. To test local attachment handling, send a [simulated Teams attachment activity](prism_parser-main/memories/repo/playground-fixes.md#verification-log). In real Teams, attach a ZIP-based `.prism` file in the bot chat. For legacy `.pzf` files, use GraphPad Prism to save a copy as `.prism` first.

## Bot workflow

```mermaid
flowchart TD
    Teams["Microsoft Teams via Azure Bot Service"] --> Auth["Production JWT validation"]
    Playground["Local Microsoft 365 Agents Playground"] --> Local["Anonymous local mode"]
    Auth --> Ingress["POST /api/messages in start_server.py"]
    Local --> Ingress
    Ingress --> Adapter["M365 CloudAdapter and AgentApplication"]
    Adapter -->|"Message"| Turn["app.py opens an owner-scoped turn"]
    Adapter -->|"/help or members added"| Help["Opening help"]
    Turn --> Uploads["Validate attachments, save accepted uploads, report rejections"]
    Uploads --> Route{"Request type"}
    Route -->|"Slash command"| Slash["Direct slash router, including user confirmation"]
    Route -->|"Natural language or file-only turn"| Agent["ai_agent.py sends prompt, scoped history and tool schemas"]
    Agent <-->|"Prompt, tool calls and results"| Azure["Azure OpenAI"]
    Agent -->|"Dispatch requested tool"| Registry["app.py TOOL_REGISTRY"]
    Slash --> Handlers["Prism tool handlers"]
    Registry --> Handlers
    Handlers --> Library["prism_extractor parses inputs and prepares data, fit results and plots"]
    Library --> Handlers
    Handlers -->|"Tool result for chat prompt"| Agent
    Handlers -->|"Direct response or review preview"| Replies["Chat reply or review preview"]
    Agent -->|"Final answer"| Replies
    Handlers -->|"Queue generated files"| Files["Private per-turn CSV, JSON and PNG artifacts"]
    Files --> Signed["bot_storage.py signs expiring asset URLs"]
    Signed --> Cards["Inline PNGs and Adaptive Card download links"]
    Replies --> Chat["Teams or Playground conversation"]
    Help --> Chat
    Cards --> Chat
    Chat -->|"Open download or load image"| Asset["GET /exports/... or GET /plots/..."]
    Asset --> Check{"Signature, expiry and file valid?"}
    Check -->|Yes| Serve["Serve file or inline PNG"]
    Check -->|No| Missing["404"]
```

Uploads are scoped to the channel, tenant, conversation, and sender. Signed links expire after 15 minutes. See [architecture and state](prism_parser-main/memories/repo/architecture.md) and [storage and delivery limits](prism_parser-main/memories/repo/hardening.md).

## Validation and deployment

On 2026-11-18, the local Playground replay used synthetic files and live Azure OpenAI. All 46 original-tool prompt checks passed. Additional runs verified signed deliveries, file and conversation isolation, saved-curve queries, fit approvals, aggregation, and chart rendering. Windows pytest reported 135 passed with one optional-fixture skip. The Azure and Teams packages were built locally. [Replay evidence and package checks](prism_parser-main/memories/repo/natural-language-validation.md#2026-11-18-integration-branch-replay)

On 2026-11-19, a Playwright replay in the Agents Playground used the seven real sample files plus synthetic fixtures with live Azure OpenAI: every tool was exercised with several phrasings over 960 live agent turns. The final complete replay of the 130-prompt matrix (on `45f7a87`) passed 129 of 130 with 0 policy problems. The one failure (listing files) was fixed and passed in three fresh conversations. A last replay on `4d487e9` passed all 74 prompts it recorded before the test machine ran out of memory. [2026-11-19 evidence](prism_parser-main/memories/repo/natural-language-validation.md#2026-11-19-real-file-natural-language-replay-main-ebea507--fixes)

Authenticated Teams and Azure validation remain pending. The 2026-11-18 rendering replay recorded 25.8 seconds p95 HTTP acknowledgment against a 10-second pilot target. [Release gates](docs/superpowers/plans/2026-11-18-prism-playground-parity.md)

## Reference

- [Application setup, usage and configuration](prism_parser-main/README.md)
- [CLI reference](prism_parser-main/docs/CLI.md) and [Microsoft 365 Agents SDK notes](prism_parser-main/SDK_README.md)
- [Azure App Service deployment](prism_parser-main/docs/DEPLOY_README.md), [Teams developer environment](prism_parser-main/devTools/TEAMS_DEV_ENVIRONMENT.md), and [manual Teams sideload steps](<sideloadbot in Microsoft Teams.md>)
- [Project memory](prism_parser-main/memories/repo/README.md), [contributing guide](prism_parser-main/CONTRIBUTING.md), [package changelog](prism_parser-main/CHANGELOG.md), and [MIT license](prism_parser-main/LICENSE)
