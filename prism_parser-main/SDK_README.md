<!-- Note 1: This file is the most comprehensive document in the project —
     it serves as both API reference and architectural decision record.
     The line-by-line documentation style is unusual for a README but
     intentional: this project uses an AI agent (gpt-4o) that can read
     this file as context, making exhaustive documentation directly useful
     for AI-assisted development and debugging.  The document follows a
     top-down structure: architecture → file inventory → connection map →
     line-by-line code docs → data pipeline → request lifecycle.  -->

# Prism Parser Agent — SDK Technical Documentation

> **Version:** 4.0.0  
> **SDK:** Microsoft 365 Agents SDK (Python) v0.8.0  
> **AI Agent:** Azure OpenAI gpt-4o with 20 tool functions  
> **Runtime:** Python 3.11+ / aiohttp  
> **Deployment:** Azure App Service (Linux) + Azure Bot Service  

---

## Table of Contents

1. [Architecture Overview](#1-architecture-overview)
2. [File Inventory — What Each File Does and Why It Exists](#2-file-inventory)
3. [How the SDK Files Connect](#3-how-the-sdk-files-connect)
4. [app.py — Line-by-Line Technical Documentation](#4-apppy--line-by-line-technical-documentation)
5. [start_server.py — Technical Documentation](#5-start_serverpy--technical-documentation)
6. [config.py — Technical Documentation](#6-configpy--technical-documentation)
7. [appManifest/manifest.json — Line-by-Line Technical Documentation](#7-appmanifestmanifestjson--line-by-line-technical-documentation)
8. [prism_extractor Package — How the Data Pipeline Works](#8-prism_extractor-package--how-the-data-pipeline-works)
9. [Data Flow: End-to-End Request Lifecycle](#9-data-flow-end-to-end-request-lifecycle)
10. [Dependencies](#10-dependencies)

---

## 1. Architecture Overview

<!-- Note 2: The architecture diagram shows a classic layered pipeline where
     each layer has exactly one responsibility.  The key design decision is
     the separation between the "agent infrastructure" (Teams → Bot Service →
     aiohttp → SDK) and the "domain logic" (prism_extractor library).  The
     prism_extractor package has ZERO dependencies on the bot framework —
     it can be used as a standalone Python library via CLI or import.  This
     separation enables independent testing and reuse.  -->

```
┌─────────────────────────────────────────────────────────────────────┐
│                     Microsoft Teams / M365 Copilot                  │
│                                                                     │
│   User types "/analyze STUDY-Y" in chat                               │
└────────────────────────┬────────────────────────────────────────────┘
                         │ HTTPS POST (Bot Framework Protocol)
                         ▼
┌─────────────────────────────────────────────────────────────────────┐
│                     Azure Bot Service                               │
│   Routes messages to registered endpoint                            │
│   App Registration ID: c357e3c1-0430-4d7a-83ee-e96f917ec2bf        │
└────────────────────────┬────────────────────────────────────────────┘
                         │ HTTPS POST /api/messages
                         ▼
┌─────────────────────────────────────────────────────────────────────┐
│  start_server.py — aiohttp Web Server (port 3978)                   │
│  ┌────────────────────────────────────────────────────────────────┐ │
│  │ jwt_authorization_middleware (validates JWT tokens)            │ │
│  │         ↓                                                     │ │
│  │ POST /api/messages → entry_point()                            │ │
│  │         ↓                                                     │ │
│  │ CloudAdapter.start_agent_process() → deserializes Activity    │ │
│  └────────────────────┬───────────────────────────────────────────┘ │
└───────────────────────┼─────────────────────────────────────────────┘
                        ▼
┌─────────────────────────────────────────────────────────────────────┐
│  app.py — AgentApplication[TurnState]                               │
│  ┌────────────────────────────────────────────────────────────────┐ │
│  │ AGENT_APP routes by activity type + text pattern:             │ │
│  │   conversation_update("membersAdded") → _help()              │ │
│  │   message("/help")                    → _help()              │ │
│  │   message("/files")                   → on_files()           │ │
│  │   activity("message") catch-all       → on_message()         │ │
│  │     ├─ /analyze  → full pipeline                             │ │
│  │     ├─ /parse    → summary                                   │ │
│  │     ├─ /metadata → document meta                             │ │
│  │     ├─ /export   → CSV + JSON                                │ │
│  │     ├─ /tables   → list tables                               │ │
│  │     ├─ /table    → show single table                         │ │
│  │     ├─ /long     → melted format                             │ │
│  │     ├─ /analyses → list analyses                             │ │
│  │     ├─ /results  → analysis result tables                    │ │
│  │     ├─ /raw      → raw datasets                              │ │
│  │     └─ fallback  → echo + suggest /help                      │ │
│  └────────────────────┬───────────────────────────────────────────┘ │
└───────────────────────┼─────────────────────────────────────────────┘
                        ▼
┌─────────────────────────────────────────────────────────────────────┐
│  prism_extractor package                                            │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │ PrismParser(file).parse() → PrismDoc                        │   │
│  │   1. DataExtractor: ZIP → temp dir → document.json          │   │
│  │      → sheet.json → data.csv → pandas DataFrame             │   │
│  │   2. AnalysisExtractor: analyses/ → parameters.json         │   │
│  │      → AnalysisModel with result_tables                     │   │
│  └──────────────────────────────────────────────────────────────┘   │
│                                                                     │
│  PrismDoc                                                           │
│  ├── .metadata   (DocumentMeta — Pydantic)                          │
│  ├── .tables     (dict[str, TableModel] — DataFrames)               │
│  ├── .analyses   (dict[str, AnalysisModel])                         │
│  └── .raw_datasets (dict[str, Any] — raw JSON)                      │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 2. File Inventory

### SDK-Required Files (Agent Infrastructure)

| File | Purpose | Why It's Needed |
|---|---|---|
| `app.py` | Main agent application — defines the bot, all command handlers, helper functions, and the entry point that starts the server. | This is the **single entry point** the SDK requires. It instantiates `AgentApplication`, registers message handlers, and calls `start_server()`. Without this file, there is no agent. |
| `start_server.py` | HTTP server bootstrap — creates an aiohttp web application, mounts the `/api/messages` endpoint, wires JWT middleware, and starts listening on port 3978. | The M365 Agents SDK needs an HTTP endpoint for Azure Bot Service to POST activities to. This file provides that HTTP layer. |
| `config.py` | Configuration class — reads `APP_ID`, `APP_PASSWORD`, and `APP_TENANT_ID` from environment variables. | Azure Bot Service requires client credentials for authentication. This file centralizes credential access for both local dev (`.env`) and Azure deployment (App Settings). |
| `appManifest/manifest.json` | Teams app manifest — declares the bot identity, scopes, command list, icons, and developer info. | Required by Microsoft Teams to install and render the agent. Teams reads this file (inside a .zip package) to know the bot's ID, what commands it supports, and how to display it. |
| `requirements.txt` | Python dependencies. | Lists the exact packages needed at deployment time: `pandas`, `pydantic`, `microsoft-agents-hosting-aiohttp`, `tabulate`. |
| `pyproject.toml` | Build configuration for the `prism-parser` package. | Defines the installable package structure so `pip install -e .` works and the `prism_extractor` module is importable. |

### Application Logic Files (Prism Parsing)

| File | Purpose | Why It's Needed |
|---|---|---|
| `prism_extractor/__init__.py` | Package init — exports `PrismParser`, `PrismDoc`, `TableModel`, `AnalysisModel`. | Makes `from prism_extractor.parser import PrismParser` work. |
| `prism_extractor/parser.py` | `PrismParser` class — orchestrator that calls `DataExtractor` then `AnalysisExtractor`, manages temp directory lifecycle. | The single class `app.py` calls to parse any `.prism` file. |
| `prism_extractor/extractors/base.py` | `PrismExtractor` base class — handles ZIP extraction, temp directory, `document.json` loading, `DocumentMeta` creation. | Shared logic reused by both `DataExtractor` and `AnalysisExtractor`. |
| `prism_extractor/extractors/data.py` | `DataExtractor` — reads sheet metadata, loads CSV data into DataFrames, resolves column names from dataset JSONs, handles replicates and X-axis detection. | This is where all the actual data extraction happens. |
| `prism_extractor/extractors/analysis.py` | `AnalysisExtractor` — reads `analyses/` directories, parses `parameters.json`, links result sheets to tables. | Extracts statistical analysis metadata from the Prism file. |
| `prism_extractor/models/containers.py` | Dataclass definitions: `PrismDoc`, `TableModel`, `AnalysisModel`. | The data structures that all parsed data lives in. |
| `prism_extractor/models/parsers.py` | Pydantic models: `DocumentMeta`, `AnalysisParameters`. | Type-safe parsing of JSON files inside the Prism archive. |
| `prism_extractor/models/constants.py` | Enums: `SheetTypes`, `DataFormats`, `AnalysisTypes`. | Named constants for Prism file internal types. |
| `analyze_prism.py` | Standalone CLI analysis script — parses a file and exports CSVs + JSON. | Reference implementation; its logic was integrated into `app.py`'s `/analyze` and `/export` commands. |

### Supporting Files

| File | Purpose |
|---|---|
| `testing/*.prism` | Test Prism files used by the agent (the `PRISM_FILES_DIR` points here). |
| `analysis_output/` | Default export directory for CSV and JSON files generated by `/export` and `/analyze`. |

---

## 3. How the SDK Files Connect

<!-- Note 3: This connection diagram is essentially a call graph rendered as
     ASCII art.  It traces the complete request path from HTTP to data return.
     The key insight is the "app dict" pattern: aiohttp stores the agent,
     adapter, and auth config in the application dictionary (req.app["..."]),
     making them available to request handlers without global state.  This is
     aiohttp's dependency injection mechanism — similar to Flask's app context
     or Express's req.app.  -->

```
                    ┌──────────────┐
                    │ manifest.json│ ← Teams reads this to register the bot
                    │ (botId = X)  │    and display command suggestions
                    └──────┬───────┘
                           │ botId must match Azure Bot Service App Registration
                           ▼
Teams sends HTTPS POST ──► start_server.py
                           │
                           │ Creates aiohttp app with:
                           │   - jwt_authorization_middleware (from SDK)
                           │   - POST /api/messages → entry_point()
                           │   - GET /api/messages → 200 OK (health check)
                           │
                           │ entry_point() calls:
                           │   start_agent_process(req, agent, adapter)
                           │   where agent = AGENT_APP from app.py
                           │   and adapter = CloudAdapter from app.py
                           ▼
                        app.py
                           │
                           │ AGENT_APP = AgentApplication[TurnState](
                           │   storage=MemoryStorage(),
                           │   adapter=CloudAdapter()
                           │ )
                           │
                           │ Registers handlers:
                           │   .conversation_update() → welcome msg
                           │   .message("/help")      → help text
                           │   .message("/files")     → file listing
                           │   .activity("message")   → main router
                           │
                           │ Handlers call helper functions:
                           │   _find_prism_file() → locates .prism in testing/
                           │   _parse_file()      → calls PrismParser
                           │   _find_table()      → case-insensitive lookup
                           │   _find_analysis()   → case-insensitive lookup
                           │   _export_tables()   → CSV + JSON to analysis_output/
                           │   _metadata_block()  → markdown table of DocumentMeta
                           ▼
                    prism_extractor/parser.py
                           │
                           │ PrismParser(file).parse():
                           │   1. DataExtractor(file).extract()
                           │      → unzips .prism → reads document.json
                           │      → iterates data sheets → loads CSVs
                           │      → builds DataFrames with column names
                           │   2. AnalysisExtractor shares same temp_dir
                           │      → reads analyses/ subdirectories
                           │      → parses parameters.json
                           │      → links result_tables to existing TableModels
                           │   3. Returns PrismDoc
                           ▼
                    config.py (used at startup for auth credentials)
                           │
                           │ DefaultConfig reads from env vars:
                           │   APP_ID     ← CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID
                           │   APP_PASSWORD ← CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET
                           │   APP_TENANT_ID ← CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID
                           │
                           │ These are consumed by AgentAuthConfiguration
                           │ for JWT token validation
```

---

## 4. app.py — Line-by-Line Technical Documentation

<!-- Note 4: Line-by-line documentation is a deliberate pedagogical choice.
     app.py is ~1730 lines and serves as both the bot's entry point AND its
     entire command implementation.  This monolithic structure is typical of
     early-stage bot projects (v1-v3 used slash commands; v4 added AI agent).
     The helper functions (_find_prism_file, _parse_file, _find_table, etc.)
     follow the "extract method" refactoring pattern — they were pulled out
     of the on_message handler to reduce nesting and enable reuse.  -->

### Lines 1–12: Module Docstring

```python
"""
Prism Parser Agent — Microsoft 365 Agents SDK
...
"""
```

Declares the module purpose. This is a **custom engine agent** — meaning it handles its own message routing logic (as opposed to a declarative agent). It wraps the `prism_extractor` package and exposes all its capabilities through Teams chat commands.

---

### Lines 14–15: Standard Library Imports

```python
import os
import sys
```

- `os` — used to get the directory of the current file (`os.path.abspath(__file__)`) and read environment variables.
- `sys` — used to manipulate `sys.path` so Python can find the `prism_extractor` package at runtime.

---

### Lines 17–23: Azure App Service Path Fix

<!-- Note 5: This sys.path manipulation is a common pattern for Azure App
     Service deployments.  The problem: Oryx (Azure's build system) may run
     the app from a different directory than where it was deployed.  The
     solution: explicitly add both the local directory AND the known Azure
     deployment path to sys.path.  The "insert(0, _p)" ensures these paths
     take priority over system packages, preventing version conflicts.  -->

```python
_app_dir = os.path.dirname(os.path.abspath(__file__))
for _p in [_app_dir, "/home/site/wwwroot"]:
    if _p not in sys.path:
        sys.path.insert(0, _p)
```

**Why this exists:**  
On Azure App Service (Linux), the Oryx build system extracts the application to `/tmp/<hash>/` at runtime. However, the original deployed files remain at `/home/site/wwwroot/`. If `prism_extractor/` isn't in the Python path, imports fail. This block ensures both the current directory AND the Azure wwwroot are on `sys.path`.

**What each line does:**
1. `_app_dir` = absolute path to the directory containing `app.py`.
2. Loop over both `_app_dir` (local dev) and `/home/site/wwwroot` (Azure).
3. If the path isn't already in `sys.path`, insert it at position 0 (highest priority).

---

### Lines 25–29: SDK Imports

```python
from microsoft_agents.hosting.core import (
    AgentApplication,
    TurnState,
    TurnContext,
    MemoryStorage,
)
```

These are the core Microsoft 365 Agents SDK types:

| Import | What It Is | What It Does |
|---|---|---|
| `AgentApplication` | The main agent class, generic over state type. | Provides the `.message()`, `.activity()`, `.conversation_update()` decorators for registering handlers. Routes incoming activities to the correct handler. |
| `TurnState` | State bag for the current conversation turn. | Holds conversation state, user state, and temp state. Managed by `MemoryStorage`. Passed as the second argument to every handler. |
| `TurnContext` | Context object for the current turn. | Provides `context.activity` (the incoming message), `context.send_activity()` (send reply), and access to the adapter. |
| `MemoryStorage` | In-memory state store. | Stores conversation state in a Python dict. State is lost on server restart. (Production would use CosmosDB.) |

---

### Line 30: CloudAdapter Import

```python
from microsoft_agents.hosting.aiohttp import CloudAdapter
```

`CloudAdapter` is the SDK's HTTP adapter for aiohttp. It handles:
- Deserializing incoming HTTP requests into `Activity` objects (Bot Framework protocol).
- Serializing outgoing responses.
- Managing the authentication pipeline (JWT token validation via the middleware in `start_server.py`).

---

### Line 31: Server Import

```python
from start_server import start_server
```

Imports the `start_server` function from `start_server.py`. This function creates the aiohttp web application and starts it. Called at the bottom of `app.py` in `__main__`.

---

### Lines 32–35: Prism Extractor Imports

```python
from prism_extractor.parser import PrismParser
from prism_extractor.models.containers import PrismDoc, TableModel, AnalysisModel
from prism_extractor.models.parsers import DocumentMeta
```

| Import | Source File | What It Provides |
|---|---|---|
| `PrismParser` | `prism_extractor/parser.py` | The main parser class. `.parse()` returns a `PrismDoc`. `.get_summary()` returns a dict with counts. |
| `PrismDoc` | `prism_extractor/models/containers.py` | Root container dataclass with `.metadata`, `.tables`, `.analyses`, `.raw_datasets`. |
| `TableModel` | `prism_extractor/models/containers.py` | Wraps a pandas DataFrame (`.data`) with sheet metadata (`.metadata`, `.sheet_id`). Has `.to_long_format()`. |
| `AnalysisModel` | `prism_extractor/models/containers.py` | Holds `.analysis_type`, `.parameters`, `.input_tables`, `.result_tables`. Has `.get_summary()`. |
| `DocumentMeta` | `prism_extractor/models/parsers.py` | Pydantic model with `.creator`, `.created`, `.format_version`, `.sheet_attributes_map`. Uses `extra="allow"` to capture unknown fields. |

---

### Lines 36–37: Standard Library Imports (continued)

```python
from pathlib import Path
import json
```

- `Path` — used throughout for file path operations (joining, globbing, checking existence).
- `json` — used to serialize export summaries and format raw dataset output.

---

### Lines 42–43: Directory Configuration

```python
PRISM_FILES_DIR = Path(__file__).parent / "testing"
EXPORT_DIR = Path(__file__).parent / "analysis_output"
```

| Constant | Resolves To | Purpose |
|---|---|---|
| `PRISM_FILES_DIR` | `prism_parser-main/testing/` | Directory where the agent looks for `.prism` files. All `/files`, `/parse`, `/analyze` commands search here. |
| `EXPORT_DIR` | `prism_parser-main/analysis_output/` | Directory where `/export` and `/analyze` write CSV files and `summary.json`. |

---

### Lines 48–50: Agent Instantiation

<!-- Note 6: This is the Composition Root pattern — the single place where
     the application's dependency graph is assembled.  AgentApplication is
     generic over TurnState, which enables type-safe access to conversation
     state in handlers.  MemoryStorage is used here (data lost on restart)
     because this bot is stateless by design — it re-parses files on every
     request.  A production bot with conversation history would use
     CosmosDB or Azure Blob Storage instead.  -->

```python
AGENT_APP = AgentApplication[TurnState](
    storage=MemoryStorage(), adapter=CloudAdapter()
)
```

**This is the central SDK object.** Everything else registers onto it.

- `AgentApplication[TurnState]` — generic type parameterized with `TurnState`. The type parameter determines what state type handlers receive.
- `storage=MemoryStorage()` — in-memory state store. Each conversation gets its own state bucket. Data lives in a Python dict and is lost on restart.
- `adapter=CloudAdapter()` — the HTTP adapter that processes incoming Bot Framework activities. Used by `start_server.py` to decode HTTP requests into typed `Activity` objects.

The resulting `AGENT_APP` object exposes:
- `.message(pattern)` — decorator to register a handler for messages matching a text pattern.
- `.activity(type)` — decorator to register a handler for activities of a given type (catch-all for "message" type).
- `.conversation_update(event)` — decorator for conversation lifecycle events.
- `.adapter` — the `CloudAdapter` instance (accessed by `start_server.py`).

---

### Lines 56–68: `_find_prism_file(name)` Helper

```python
def _find_prism_file(name: str) -> Path | None:
```

**Purpose:** Locate a `.prism` file by name using a three-step search strategy.

**Step 1 (Lines 58–60):** Try the input as an exact/absolute path.
```python
exact = Path(name)
if exact.is_file():
    return exact
```
If the user passed a full path and the file exists, return it directly.

**Step 2 (Lines 62–64):** Try appending the name to `PRISM_FILES_DIR`.
```python
candidate = PRISM_FILES_DIR / name
if candidate.is_file():
    return candidate
```
Looks for an exact filename match in `testing/`.

**Step 3 (Lines 66–70):** Partial, case-insensitive fuzzy match.
```python
if PRISM_FILES_DIR.is_dir():
    lower = name.lower()
    for f in PRISM_FILES_DIR.glob("*.prism"):
        if lower in f.name.lower():
            return f
```
Globs all `.prism` files in the directory and checks if the search term appears anywhere in the filename (case-insensitive). This is why users can type `/analyze STUDY-Y` instead of the full filename.

**Returns:** `Path` to the file if found, `None` otherwise.

---

### Lines 73–77: `_available_files()` Helper

```python
def _available_files() -> list[str]:
```

Returns a sorted list of `.prism` filenames from `PRISM_FILES_DIR`. Used by `/files` and the welcome/help message to show available files.

---

### Lines 80–85: `_parse_file(path)` Helper

```python
def _parse_file(path: Path) -> tuple[PrismParser, PrismDoc, dict]:
    parser = PrismParser(str(path))
    doc = parser.parse()
    summary = parser.get_summary()
    return parser, doc, summary
```

**Central data-loading function.** Called by almost every command handler.

1. Creates a `PrismParser` with the file path.
2. Calls `.parse()` which:
   - Instantiates `DataExtractor`, unzips the file, reads `document.json`, extracts tables and raw datasets.
   - Instantiates `AnalysisExtractor`, reads `analyses/` subdirectories, links result tables.
   - Cleans up the temp directory.
   - Returns a fully populated `PrismDoc`.
3. Calls `.get_summary()` which re-parses the file and returns `{tables: int, analyses: int, datasets: int, creator: str}`.

**Returns:** Tuple of (parser, document, summary dict).

**Note:** `get_summary()` calls `parse()` again internally, so the file is actually parsed twice. This is a known inefficiency — the summary could be derived from the `doc` object directly.

---

### Lines 88–93: `_find_table(doc, table_name)` Helper

```python
def _find_table(doc: PrismDoc, table_name: str) -> tuple[str, TableModel] | None:
```

Case-insensitive lookup into `doc.tables`. Iterates all table names and compares lowered strings. Returns the (actual_name, TableModel) tuple or `None`.

Used by `/table` and `/long` commands.

---

### Lines 96–101: `_find_analysis(doc, name)` Helper

```python
def _find_analysis(doc: PrismDoc, name: str) -> tuple[str, AnalysisModel] | None:
```

Same pattern as `_find_table`: case-insensitive lookup into `doc.analyses`. Used by `/results`.

---

### Lines 104–109: `_cols_preview(columns, limit=5)` Helper

```python
def _cols_preview(columns, limit: int = 5) -> str:
```

Truncates column lists for display in Teams messages. Takes the first 5 column names, joins them as a comma-separated string, and appends "..." if there are more. This prevents Teams messages from exceeding the ~28KB size limit when tables have 100+ columns.

---

### Lines 112–151: `_export_tables(doc, prism_path)` Helper

```python
def _export_tables(doc: PrismDoc, prism_path: Path) -> list[str]:
```

**This mirrors the export logic from `analyze_prism.py`.**

**Lines 114:** Creates `analysis_output/` directory if it doesn't exist.

**Lines 117–120:** Iterates every table in `doc.tables`:
- Sanitizes the table name (replaces spaces and slashes with underscores).
- Writes the DataFrame to CSV using `table.data.to_csv()`.
- Appends the filename to the `created` list.

**Lines 122–145:** Builds a `summary_data` dict containing:
- `file` — path to the original Prism file.
- `metadata` — creator, created date, format version from `DocumentMeta`.
- `tables` — for each table: shape, column names, row count.
- `analyses` — for each analysis: source table (first input), analysis type.

**Lines 147–150:** Writes `summary.json` with `json.dump()`, using `indent=2` for readability and `default=str` to handle non-serializable types.

**Returns:** List of created filenames.

---

### Lines 154–178: `_metadata_block(meta)` Helper

```python
def _metadata_block(meta: DocumentMeta) -> str:
```

Formats a `DocumentMeta` object as a markdown table for display in Teams.

**Lines 155–159:** Adds the three core fields (creator, created, format_version) as table rows. Uses `'—'` as fallback for `None` values.

**Lines 161–164:** Discovers extra fields. Because `DocumentMeta` uses `extra="allow"`, Pydantic stores any unknown JSON keys in the model's `__dict__`. This block iterates `meta.__dict__`, skips known fields and private attributes, and adds any extras as additional table rows.

**Lines 166–172:** Formats the `sheet_attributes_map`. This map (from `document.json`) maps sheet UUIDs to their display attributes. For each entry, it extracts the `title` field and joins them into a comma-separated "Sheets" row.

**Returns:** A complete markdown table string with header.

---

### Lines 183–211: `_help()` Handler (Welcome + /help)

```python
async def _help(context: TurnContext, _: TurnState):
```

**Triggered by:**
- `AGENT_APP.conversation_update("membersAdded")` — fires when the user first opens a chat with the bot.
- `AGENT_APP.message("/help")` — fires when the user types `/help`.

**What it does:**
1. Calls `_available_files()` to get the list of `.prism` files.
2. Formats a multi-section help message with all 13 commands grouped into Core, Table, Analysis, and Data & Export categories.
3. Sends the message via `context.send_activity()`.

---

### Lines 214–215: Handler Registration

```python
AGENT_APP.conversation_update("membersAdded")(_help)
AGENT_APP.message("/help")(_help)
```

These lines register `_help` as the handler for two events:
1. **`conversation_update("membersAdded")`** — the Bot Framework sends this activity when a user opens a new conversation with the bot. The SDK calls `_help` automatically, showing the welcome message.
2. **`message("/help")`** — exact text match. When the user types exactly `/help`, this handler fires before the catch-all `on_message`.

---

### Lines 218–224: `/files` Handler

```python
@AGENT_APP.message("/files")
async def on_files(context: TurnContext, _: TurnState):
```

Pattern-matched handler for the exact text `/files`. Calls `_available_files()` and formats the result as a bullet list. If no files are found, reports the directory that was searched.

---

### Lines 227–232: `on_message()` Catch-All Handler

```python
@AGENT_APP.activity("message")
async def on_message(context: TurnContext, _: TurnState):
    text = (context.activity.text or "").strip()
    lower = text.lower()
```

**This is the main command router.** It's registered with `@AGENT_APP.activity("message")`, which catches ALL message activities that weren't already handled by specific `.message()` registrations (i.e., everything except `/help` and `/files`).

**Line 229:** Extracts the message text from `context.activity.text`. The `or ""` handles None (e.g., if the activity has no text). `.strip()` removes whitespace.

**Line 230:** Lowercases for case-insensitive command matching.

The rest of `on_message` is an `if/elif/else` chain that routes to command-specific logic:

---

### Lines 233–298: `/analyze` Command Block

<!-- Note 7: The /analyze command is the "kitchen sink" — it runs every
     capability in sequence (parse, metadata, table listing, analysis listing,
     CSV export).  This is intentional for the primary use case: a scientist
     uploads a Prism file and wants a complete overview in one message.
     The trade-off is that it parses the file twice (once in _parse_file,
     once in get_summary) and can produce very long Teams messages.  -->

```python
if lower.startswith("/analyze"):
    filename = text[len("/analyze"):].strip()
```

**This is the most comprehensive command — it runs the full analysis pipeline.**

**Data sourcing chain:**
1. **Line 235:** Extracts the filename argument by slicing off `/analyze` from the text.
2. **Line 240:** Calls `_find_prism_file(filename)` to locate the file (fuzzy match).
3. **Line 246:** Calls `_parse_file(path)` → `PrismParser(path).parse()` → returns (parser, doc, summary).
4. **Lines 249–253:** Reads `doc.metadata` (a `DocumentMeta` Pydantic model) and calls `_metadata_block(meta)` to format it as markdown.
5. **Lines 256–261:** Reads `summary` dict for counts of tables, analyses, datasets.
6. **Lines 264–273:** Iterates `doc.tables` (dict of TableModel). For each table:
   - Gets shape from `table.data.shape` (a pandas tuple of (rows, cols)).
   - Gets first 5 column names via `_cols_preview()`.
   - Gets index name from `table.data.index.name`.
7. **Lines 276–283:** If analyses exist, iterates `doc.analyses`. For each analysis:
   - Gets `analysis.input_tables` (list of input table names).
   - Gets `analysis.result_tables.keys()` (names of result tables).
   - Gets `analysis.analysis_type` (string, often "unknown").
8. **Lines 286–292:** Calls `_export_tables(doc, path)` which writes every table as CSV and creates `summary.json`.
9. **Line 294:** Joins all parts with newlines and sends as a single Teams message.

---

### Lines 301–325: `/parse` Command Block

```python
elif lower.startswith("/parse"):
    filename = text[len("/parse"):].strip()
```

Lighter than `/analyze` — parses the file and shows summary counts + core metadata fields, but does NOT export files.

**Data sources:** `summary['tables']`, `summary['analyses']`, `summary['datasets']` from `parser.get_summary()`, plus `meta.creator`, `meta.created`, `meta.format_version` from `doc.metadata`.

---

### Lines 328–344: `/metadata` Command Block

```python
elif lower.startswith("/metadata"):
```

Calls `_parse_file()`, then formats full metadata using `_metadata_block(doc.metadata)`. This includes extra Pydantic fields and the sheet attributes map.

---

### Lines 347–366: `/export` Command Block

```python
elif lower.startswith("/export"):
```

Parses the file, calls `_export_tables(doc, path)`, lists the created filenames. Does NOT show table data — just confirms export.

---

### Lines 369–389: `/tables` Command Block

```python
elif lower.startswith("/tables"):
```

Iterates `doc.tables` and formats a markdown table showing each table's name, row count, column count, and first 5 column names. Uses `table.data.shape` for dimensions and `_cols_preview(table.data.columns)` for truncated column list.

---

### Lines 392–424: `/long` Command Block

```python
elif lower.startswith("/long "):
```

**Line 393:** Splits the argument on `|` to get filename and table name.

**Line 406:** Calls `_find_table(doc, table_name)` for case-insensitive lookup.

**Lines 413–415:** Calls `tobj.to_long_format()` on the `TableModel`. This calls `self.data.melt()` on the pandas DataFrame, converting wide-format data (one column per dataset/replicate) into long format with columns `[variable, value]`. Shows first 15 rows via `.head(15).to_markdown()` (requires `tabulate`).

---

### Lines 427–453: `/table` Command Block

```python
elif lower.startswith("/table "):
```

Same pattern as `/long`: splits on `|`, finds the table, then shows `tobj.data.head(10).to_markdown()` — first 10 rows in markdown table format.

---

### Lines 456–492: `/results` Command Block

```python
elif lower.startswith("/results "):
```

**Line 472:** Calls `_find_analysis(doc, analysis_name)` for case-insensitive lookup.

**Lines 480–486:** Iterates `aobj.result_tables` (dict of TableModel). For each result table, shows the shape and first 10 rows as markdown. Result tables are populated by `AnalysisExtractor._extract_result_sheets()`, which links analysis results to tables already parsed by `DataExtractor`.

---

### Lines 495–527: `/analyses` Command Block

```python
elif lower.startswith("/analyses"):
```

Iterates all analyses in `doc.analyses`. For each:
- Calls `analysis.get_summary()` → returns `{type, inputs, results}` with counts.
- Shows `analysis.analysis_type`, `analysis.input_tables`, `analysis.result_tables.keys()`.
- If `analysis.parameters` exists (dict from `parameters.json`), serializes it as JSON and truncates to 500 chars.

---

### Lines 530–588: `/raw` Command Block

```python
elif lower.startswith("/raw"):
```

**Two modes:**
1. **List mode** (no `|`): Iterates `doc.raw_datasets` (dict populated by `DataExtractor._load_raw_datasets()`). For each dataset, extracts the title from the JSON object (handles both string and dict-with-`string` formats).
2. **Detail mode** (with `|`): Does case-insensitive partial match on dataset ID, then serializes the raw JSON with `json.dumps()`, truncated to 3000 chars.

---

### Lines 591–594: Fallback Handler

```python
else:
    await context.send_activity(
        f"I received: *{text}*\n\nType `/help` for available commands."
    )
```

Catches any message that doesn't match a known command. Echoes the input and suggests `/help`.

---

### Lines 599–607: Entry Point (`__main__`)

```python
if __name__ == "__main__":
    from microsoft_agents.hosting.core import AgentAuthConfiguration

    auth_config = AgentAuthConfiguration(anonymous_allowed=True)

    try:
        start_server(AGENT_APP, auth_config)
    except Exception as error:
        raise error
```

**Line 600:** Imports `AgentAuthConfiguration` only when running directly (not when imported as a module).

**Line 602:** Creates auth config with `anonymous_allowed=True`. This **bypasses JWT token validation** — required for local development with Teams App Tester / Playground. In production on Azure, the SDK reads the app credentials from environment variables and validates tokens from Azure Bot Service.

**Line 605:** Calls `start_server(AGENT_APP, auth_config)` which:
1. Creates the aiohttp `Application`.
2. Mounts the JWT middleware.
3. Registers `POST /api/messages` and `GET /api/messages`.
4. Stores `AGENT_APP`, the CloudAdapter, and the auth config on the aiohttp app dict.
5. Calls `run_app()` on port 3978 — this blocks and starts handling requests.

---

## 5. start_server.py — Technical Documentation

### Full Source (37 lines)

```python
from os import environ
from microsoft_agents.hosting.core import AgentApplication, AgentAuthConfiguration
from microsoft_agents.hosting.aiohttp import (
    start_agent_process,
    jwt_authorization_middleware,
    CloudAdapter,
)
from aiohttp.web import Request, Response, Application, run_app
```

**Imports:**

| Import | From | Purpose |
|---|---|---|
| `environ` | `os` | Read the `PORT` environment variable. |
| `AgentApplication` | SDK core | Type hint for the agent parameter. |
| `AgentAuthConfiguration` | SDK core | Type hint for the auth config parameter. |
| `start_agent_process` | SDK aiohttp | SDK function that processes an HTTP request into a Bot Framework activity, routes it through the adapter to the agent, and returns an HTTP response. |
| `jwt_authorization_middleware` | SDK aiohttp | aiohttp middleware that validates JWT Bearer tokens on incoming requests. Uses `agent_configuration` from the app dict. |
| `CloudAdapter` | SDK aiohttp | The adapter type for extracting from the app dict. |
| `Request`, `Response`, `Application`, `run_app` | `aiohttp.web` | Standard aiohttp web server types. |

### The `start_server` Function

```python
def start_server(
    agent_application: AgentApplication, auth_configuration: AgentAuthConfiguration
):
```

Takes the `AGENT_APP` instance from `app.py` and the auth configuration.

#### `entry_point` (inner function)

```python
async def entry_point(req: Request) -> Response:
    agent: AgentApplication = req.app["agent_app"]
    adapter: CloudAdapter = req.app["adapter"]
    return await start_agent_process(req, agent, adapter)
```

This is the request handler for `POST /api/messages`. On every incoming request:
1. Retrieves the `AgentApplication` from the aiohttp app dict (`req.app["agent_app"]`).
2. Retrieves the `CloudAdapter` from the aiohttp app dict.
3. Calls `start_agent_process()` — an SDK function that:
   - Reads the request body (JSON Activity).
   - Validates the auth token (via the middleware).
   - Deserializes the Activity.
   - Calls `adapter.process_activity()` which routes to the appropriate handler in `AGENT_APP`.
   - Returns the HTTP response.

#### App Configuration

```python
APP = Application(middlewares=[jwt_authorization_middleware])
APP.router.add_post("/api/messages", entry_point)
APP.router.add_get("/api/messages", lambda _: Response(status=200))
APP["agent_configuration"] = auth_configuration
APP["agent_app"] = agent_application
APP["adapter"] = agent_application.adapter
```

| Line | What It Does |
|---|---|
| `Application(middlewares=[jwt_authorization_middleware])` | Creates an aiohttp web app with JWT validation middleware applied to all routes. |
| `add_post("/api/messages", entry_point)` | Registers the POST handler — this is the endpoint Azure Bot Service sends activities to. |
| `add_get("/api/messages", ...)` | Health check endpoint — returns 200 OK. Used by Azure App Service health probes. |
| `APP["agent_configuration"]` | Stored so the JWT middleware can access it to validate tokens. |
| `APP["agent_app"]` | Stored so the entry_point can access the agent application. |
| `APP["adapter"]` | Stored so the entry_point can access the CloudAdapter. |

#### Server Start

```python
run_app(APP, host="0.0.0.0", port=int(environ.get("PORT", 3978)))
```

Starts the aiohttp server:
- **`host="0.0.0.0"`** — listens on all network interfaces (required for both local dev and Azure container).
- **`port`** — reads from the `PORT` environment variable, defaults to 3978. Azure App Service sets `PORT` when it deploys.

---

## 6. config.py — Technical Documentation

```python
class DefaultConfig:
    PORT = int(os.environ.get("PORT", 3978))
    APP_ID = os.environ.get("CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID", "")
    APP_PASSWORD = os.environ.get("CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET", "")
    APP_TENANT_ID = os.environ.get("CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID", "")
```

| Attribute | Environment Variable | Purpose |
|---|---|---|
| `PORT` | `PORT` | Server listening port. Default 3978 (Bot Framework convention). |
| `APP_ID` | `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID` | Microsoft Entra ID (formerly Azure AD) Application (client) ID. Required for Bot-to-Bot Framework authentication. |
| `APP_PASSWORD` | `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET` | Client secret for the app registration. Used to mint tokens when the bot sends proactive messages. |
| `APP_TENANT_ID` | `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID` | Entra ID tenant ID. SingleTenant apps are scoped to one organization. |

**The double-underscore naming convention** (`CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID`) is the Microsoft 365 Agents SDK's expected format. This maps to a nested configuration hierarchy in the SDK.

**Where these values come from:**
- **Local dev:** `.env` file in the project root.
- **Azure:** App Service → Settings → Configuration → Application Settings.

**Note:** `config.py` defines these values but the current `app.py` uses `AgentAuthConfiguration(anonymous_allowed=True)` for local dev, bypassing credential validation entirely. In production, the SDK reads these environment variables directly.

---

## 7. appManifest/manifest.json — Line-by-Line Technical Documentation

### Schema Declaration (Line 2)

```json
"$schema": "https://developer.microsoft.com/json-schemas/teams/v1.17/MicrosoftTeams.schema.json"
```

Points to the official Microsoft Teams manifest JSON schema, version 1.17. Teams validates the manifest against this schema during app installation. The schema defines what fields are allowed, required, and their types.

---

### Manifest Version (Line 3)

```json
"manifestVersion": "1.17"
```

Declares the manifest format version. Must match the schema version. Version 1.17 supports bots, tabs, messaging extensions, and the latest Teams app features. This determines what capabilities the manifest can declare.

---

### App Version (Line 4)

```json
"version": "1.0.0"
```

The semantic version of YOUR application. Teams uses this for update detection — when you upload a new manifest with a higher version, Teams prompts admins/users to update. Must follow semver format.

---

### App ID (Line 5)

```json
"id": "c357e3c1-0430-4d7a-83ee-e96f917ec2bf"
```

**Critical:** This is the Microsoft Entra ID Application (client) ID from your Azure App Registration. It MUST match:
1. The `APP_ID` environment variable in `config.py`.
2. The Azure Bot Service's "Microsoft App ID".
3. The `botId` field in the `bots` array below.

This UUID uniquely identifies the agent across all of Microsoft 365.

---

### Developer Information (Lines 6–11)

```json
"developer": {
    "name": "Prism Parser",
    "websiteUrl": "https://azweb53i66j2neilcy.azurewebsites.net",
    "privacyUrl": "https://azweb53i66j2neilcy.azurewebsites.net/privacy",
    "termsOfUseUrl": "https://azweb53i66j2neilcy.azurewebsites.net/terms"
}
```

| Field | Purpose |
|---|---|
| `name` | Developer/organization name shown in the app details page in Teams. |
| `websiteUrl` | Link to the developer's website. Shown in the app's "About" tab. Points to the Azure App Service URL. |
| `privacyUrl` | Link to the privacy policy. **Required** for all Teams apps. Teams displays this in the app consent dialog. |
| `termsOfUseUrl` | Link to the terms of use. **Required** for all Teams apps. Displayed alongside the privacy policy. |

---

### Name Fields (Lines 12–15)

```json
"name": {
    "short": "Prism Parser",
    "full": "Prism File Parser Agent"
}
```

| Field | Max Length | Where It Appears |
|---|---|---|
| `short` | 30 chars | App title in the Teams app bar, chat header, search results, app store tiles. |
| `full` | 100 chars | Full name shown in the app details page (when users click "About"). |

---

### Description Fields (Lines 16–19)

```json
"description": {
    "short": "Parse and analyse GraphPad Prism files",
    "full": "A Microsoft 365 agent that extracts tables, analyses, and metadata from GraphPad Prism (.prism) files. Ask it to parse files, list tables, show specific data, and review statistical analyses."
}
```

| Field | Max Length | Where It Appears |
|---|---|---|
| `short` | 80 chars | Shown alongside the app name in search results and app store tiles. |
| `full` | 4000 chars | Shown in the full app details page. Should describe all capabilities. |

---

### Icons (Lines 20–23)

```json
"icons": {
    "outline": "outline.png",
    "color": "color.png"
}
```

| Icon | Size | Format | Usage |
|---|---|---|---|
| `outline` | 32x32 px | PNG, transparent background, white foreground only | Shown in the Teams app bar (left rail) and when the app is pinned. |
| `color` | 192x192 px | PNG, any colors, transparent or colored background | Shown in the app store, app details page, and app install dialog. |

These files must be included alongside `manifest.json` in the Teams app package (a `.zip` file containing `manifest.json` + both icon PNGs).

---

### Accent Color (Line 24)

```json
"accentColor": "#4F6BED"
```

A hex color code used as the background color behind the outline icon in certain Teams UI surfaces. Must be a valid hex color. `#4F6BED` is a blue/purple that matches Microsoft's design language.

---

### Bots Array (Lines 25–53)

```json
"bots": [
    {
        "botId": "c357e3c1-0430-4d7a-83ee-e96f917ec2bf",
        ...
    }
]
```

This array declares one or more bot capabilities for the app.

#### `botId` (Line 27)

```json
"botId": "c357e3c1-0430-4d7a-83ee-e96f917ec2bf"
```

**Must match the top-level `id` field AND the Azure App Registration client ID.** This tells Teams which Azure Bot Service registration to use when routing messages.

#### `scopes` (Lines 28–32)

```json
"scopes": [
    "personal",
    "team",
    "groupChat"
]
```

| Scope | Meaning |
|---|---|
| `personal` | The bot can be used in 1:1 chats (user directly messages the bot). |
| `team` | The bot can be added to a Teams channel and receive messages @mentioned there. |
| `groupChat` | The bot can be added to a group chat (not a channel). |

All three scopes are enabled, meaning the bot works in any Teams conversation context.

#### `supportsFiles` (Line 33)

```json
"supportsFiles": true
```

Declares that the bot can receive file attachments. When a user attaches a file to a message in chat, Teams includes the file attachment in the activity's `attachments` array. Currently the agent doesn't process uploaded files (that's Phase 6b), but this flag is set to `true` in preparation.

#### `isNotificationOnly` (Line 34)

```json
"isNotificationOnly": false
```

If `true`, the bot can only SEND messages (proactive), not receive them. Set to `false` because this is an interactive bot — it must receive and respond to user commands.

#### `commandLists` (Lines 35–52)

```json
"commandLists": [
    {
        "scopes": ["personal"],
        "commands": [...]
    }
]
```

The `commandLists` array defines **command suggestions** that Teams displays in the compose box when a user starts typing `/`. Each command list is scoped to specific contexts.

**`scopes: ["personal"]`** — these commands appear only in 1:1 personal chats (not in channels or group chats).

Each command object:

```json
{ "title": "/help", "description": "Show available commands" }
```

| Field | Purpose |
|---|---|
| `title` | The command text. When a user clicks it, Teams inserts this text into the compose box. Must start with `/`. |
| `description` | Short description shown next to the command in the suggestion dropdown. |

**Complete command list (12 commands):**

| # | Command | Description | Maps to (in app.py) |
|---|---|---|---|
| 1 | `/help` | Show available commands | `_help()` via `AGENT_APP.message("/help")` |
| 2 | `/files` | List available Prism files | `on_files()` via `AGENT_APP.message("/files")` |
| 3 | `/analyze` | Full analysis: metadata + tables + analyses + export | `/analyze` branch in `on_message()` |
| 4 | `/parse` | Parse a Prism file and show summary with metadata | `/parse` branch in `on_message()` |
| 5 | `/metadata` | Show full document metadata | `/metadata` branch in `on_message()` |
| 6 | `/tables` | List all tables in a Prism file | `/tables` branch in `on_message()` |
| 7 | `/table` | Show a specific table (usage: /table file \| name) | `/table` branch in `on_message()` |
| 8 | `/long` | Show table in long/melted format | `/long` branch in `on_message()` |
| 9 | `/analyses` | List analyses with parameters and result tables | `/analyses` branch in `on_message()` |
| 10 | `/results` | Show result tables for an analysis | `/results` branch in `on_message()` |
| 11 | `/export` | Export all tables to CSV + summary JSON | `/export` branch in `on_message()` |
| 12 | `/raw` | List or view raw datasets | `/raw` branch in `on_message()` |

---

## 8. prism_extractor Package — How the Data Pipeline Works

### What a .prism File Is

<!-- Note 8: Understanding the .prism file format is essential for working
     with this codebase.  GraphPad Prism uses a proprietary but predictable
     format: a ZIP archive containing JSON metadata and CSV data.  The key
     structural insight is the UUID-based indirection: document.json maps
     sheet UUIDs to attributes, sheet.json maps to table UUIDs, and table
     directories contain headerless CSVs.  Column names live separately in
     dataset JSON files (data/sets/).  This separation means the extraction
     pipeline must "join" metadata from multiple JSON files to reconstruct
     a meaningful DataFrame — which is exactly what DataExtractor does.  -->

A GraphPad Prism `.prism` file is a **ZIP archive** containing:

```
<file>.prism (ZIP)
├── document.json          ← Root document: metadata, sheet IDs, sheet attributes
├── data/
│   ├── sheets/
│   │   ├── <sheet_uuid>/
│   │   │   └── sheet.json ← Sheet metadata: table UID, dataset IDs, X-axis dataset ID
│   │   └── ...
│   ├── tables/
│   │   ├── <table_uuid>/
│   │   │   └── data.csv   ← Raw numerical data (no headers)
│   │   └── ...
│   └── sets/
│       ├── <dataset_uuid>.json  ← Dataset metadata: title, replicates, ranges
│       └── ...
└── analyses/
    ├── <analysis_uuid>/
    │   ├── parameters.json     ← Analysis type, constants, parameters
    │   └── result_sheets/
    │       └── <sheet_uuid>.json
    └── ...
```

### Extraction Pipeline

#### Step 1: `PrismExtractor.extract()` (base.py)

1. Creates a temp directory with `tempfile.mkdtemp()`.
2. Extracts the ZIP archive into the temp directory.
3. Reads `document.json` and parses it into a `DocumentMeta` Pydantic model.
4. Returns a `PrismDoc` with metadata populated (tables and analyses empty).

#### Step 2: `DataExtractor.extract()` (data.py)

Extends the base by calling `_extract_tables()` and `_load_raw_datasets()`.

**`_extract_tables()` flow:**
1. Reads `document.json` → gets `sheets.data` (list of data sheet UUIDs) and `sheetAttributesMap` (UUID → title mapping).
2. For each sheet UUID, calls `_process_data_sheet()`.

**`_process_data_sheet()` flow:**
1. Reads `data/sheets/<sheet_id>/sheet.json` → gets `table.uid`, `table.xDataSet`, `table.rowTitlesDataSet`, `table.dataSets`.
2. Reads `data/tables/<table_uid>/data.csv` into a pandas DataFrame (no headers — `header=None`).
3. **Index determination:**
   - If both `rowTitlesDataSet` and `xDataSet` exist → MultiIndex (RowTitles + XData from first 2 columns).
   - If only `xDataSet` exists → checks if the first CSV column looks like X-axis data (numeric, monotonic, mostly unique) using `_is_first_column_x_axis()`. If yes, uses it as the index.
   - Otherwise → `RangeIndex(0, n)`.
4. **Column naming:** Reads `data/sets/<dataset_id>.json` for each dataset ID → extracts `title.string` as the column name.
5. **Replicate handling:** If CSV has more columns than datasets (e.g., 108 columns for 9 datasets × 12 replicates), creates a `MultiIndex` with levels `[Dataset, Replicate]` (e.g., `("Treatment A", "Rep_1")`).
6. Gets the table title from `sheetAttributesMap[sheet_id].title`.
7. Stores the result as `document.tables[title] = TableModel(sheet_id, dataframe, sheet_metadata)`.

**`_load_raw_datasets()` flow:**
- Reads every `.json` file in `data/sets/` and stores the raw JSON in `document.raw_datasets[uuid]`.

#### Step 3: `AnalysisExtractor._extract_analyses()` (analysis.py)

1. Iterates directories in `analyses/`.
2. For each, reads `parameters.json` → parses into `AnalysisParameters` Pydantic model → extracts `analysis_type` and `parameters`.
3. Creates an `AnalysisModel` with the parsed data.
4. Calls `_extract_result_sheets()` — checks if any sheet IDs in `result_sheets/` match keys in `document.tables` and links them.

#### Step 4: Cleanup

`PrismParser.parse()` uses a `try/finally` block to ensure `data_extractor.cleanup()` is called, which deletes the temp directory with `shutil.rmtree()`.

---

## 9. Data Flow: End-to-End Request Lifecycle

<!-- Note 9: This walkthrough traces a single request through all 12 steps
     from Teams UI to bot response.  It's the most useful debugging aid in
     this document — when something breaks, find which step failed and you
     know exactly which file and function to investigate.  Step 8 shows the
     fuzzy file matching in action ("STUDY-Y" matches the full filename via
     case-insensitive substring search).  Step 11 shows the hidden tabulate
     dependency — if tabulate is missing, .to_markdown() silently fails.  -->

**Example: User sends `/table STUDY-Y | Survival`**

```
1. Teams client → Azure Bot Service → POST /api/messages
   Body: { "type": "message", "text": "/table STUDY-Y | Survival", ... }

2. start_server.py: jwt_authorization_middleware validates JWT token

3. start_server.py: entry_point() calls start_agent_process(req, agent, adapter)

4. SDK: CloudAdapter deserializes JSON → Activity object
   Activity.text = "/table STUDY-Y | Survival"

5. SDK: AgentApplication routes Activity to handlers:
   - "/help" → no match
   - "/files" → no match
   - activity("message") → on_message() ← catches this

6. app.py: on_message()
   text = "/table STUDY-Y | Survival"
   lower.startswith("/table ") → True

7. app.py: Splits on "|" → filename="STUDY-Y", table_name="Survival"

8. app.py: _find_prism_file("STUDY-Y")
   → Exact path check: fails
   → testing/STUDY-Y: fails
   → Glob *.prism, "xgvhd" in "xgvhd hooke in vivo poc cd45 10 and 30.prism" → match!
   → Returns Path("testing/File_K.prism")

9. app.py: _parse_file(path)
   → PrismParser(path).parse()
     → DataExtractor.extract():
       - Unzips .prism to /tmp/abc123/
       - Reads document.json → DocumentMeta
       - Iterates 4 data sheets:
         - Body weight → 26 rows × 108 cols (MultiIndex: 9 groups × 12 reps)
         - GVHD Score → 11 rows × 108 cols
         - Survival → 69 rows × 8 cols
         - 10% body weight loss → 68 rows × 8 cols
       - Loads 100 raw datasets from data/sets/
     → AnalysisExtractor._extract_analyses():
       - Reads 2 analysis directories
       - Links result sheets
     → Cleanup: deletes /tmp/abc123/
   → Returns (parser, PrismDoc, summary_dict)

10. app.py: _find_table(doc, "Survival")
    → Iterates doc.tables, "survival" == "survival" → match
    → Returns ("Survival", TableModel)

11. app.py: tobj.data.head(10).to_markdown()
    → pandas renders first 10 rows as markdown table
    → Requires tabulate package

12. app.py: context.send_activity(formatted_message)
    → SDK sends response through CloudAdapter
    → Azure Bot Service routes response back to Teams
    → User sees markdown-formatted table in chat
```

---

## 10. Dependencies

<!-- Note 10: The dependency list is intentionally minimal for the core bot
     (4 packages).  The full requirements.txt (see DEPLOY_README.md) includes
     ~20 packages for plotting, tracing, and the AI agent.  The "transitive
     dependencies" section documents hidden requirements that aren't imported
     directly but are needed at runtime — cryptography is the most critical
     (see Bug #1 in DEPLOY_README.md for the full story).  -->

### requirements.txt

```
pandas>=1.5.0                         # DataFrame operations, CSV I/O, to_markdown()
pydantic>=2.0.0                       # JSON parsing for document.json, parameters.json
microsoft-agents-hosting-aiohttp>=0.8.0  # M365 Agents SDK (includes aiohttp, Bot Framework protocol)
tabulate>=0.9.0                       # Required by pandas .to_markdown() method
```

| Package | Used By | Purpose |
|---|---|---|
| `pandas` | `DataExtractor`, `TableModel`, all table display commands | Reads CSVs, stores data as DataFrames, provides `.shape`, `.head()`, `.to_markdown()`, `.melt()`, MultiIndex support. |
| `pydantic` | `DocumentMeta`, `AnalysisParameters` | Type-safe parsing of JSON with `model_validate()`. `extra="allow"` captures unknown fields. |
| `microsoft-agents-hosting-aiohttp` | `app.py`, `start_server.py` | The entire agent runtime: `AgentApplication`, `TurnState`, `TurnContext`, `CloudAdapter`, `MemoryStorage`, `start_agent_process`, `jwt_authorization_middleware`. |
| `tabulate` | Indirectly via `pandas.to_markdown()` | Renders DataFrames as ASCII/markdown tables. Not imported directly but required at runtime. |

### Transitive Dependencies (installed by the SDK)

| Package | Pulled In By |
|---|---|
| `aiohttp` | `microsoft-agents-hosting-aiohttp` |
| `pyjwt` | JWT token validation in the middleware |
| `cryptography` | JWT RS256 signature verification |

---

## Appendix: Quick Reference

### Running Locally

```bash
cd prism_parser-main
.\venv\Scripts\activate          # Windows
python app.py                    # Starts on port 3978
# In another terminal:
teamsapptester start --app-endpoint http://localhost:3978/api/messages
```

### Key URLs

| URL | Purpose |
|---|---|
| `http://localhost:3978/api/messages` | Local bot endpoint |
| `https://azweb53i66j2neilcy.azurewebsites.net/api/messages` | Production Azure endpoint |

### Environment Variables

| Variable | Required | Default |
|---|---|---|
| `PORT` | No | `3978` |
| `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID` | Production | `""` |
| `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET` | Production | `""` |
| `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID` | Production | `""` |
