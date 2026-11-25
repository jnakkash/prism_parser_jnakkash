# Copilot Instructions: Prism Parser

> Full project context is in [AGENTS.md](../AGENTS.md). This file covers coding-specific guidance.

## Build & Run

```bash
pip install -r requirements.txt
python app.py --local          # local dev on port 3978
pytest testing/                # run tests
pip install -e ".[dev]"        # install with dev tools (black, isort, flake8, mypy, pytest)
```

## When Adding a New Tool

1. Add JSON schema to the `TOOLS` list in `ai_agent.py`
2. Create `tool_<name>()` function in `app.py` returning a markdown string
3. Register in `TOOL_REGISTRY` dict in `app.py`
4. Update the AI system prompt routing rules if needed

## When Modifying Parsing Logic

- All parsing lives in `prism_extractor/` — never add parsing to `app.py`
- `.prism` files are ZIP archives containing XML; use `PrismParser` as entry point
- Test with real files in `testing/` (e.g., `File_E.prism`)

## Code Style

- Type hints: `X | None` (Python 3.10+ syntax), no `Optional`
- Paths: `pathlib.Path`, never string concatenation
- Formatting: Black (line-length default) + isort
- Commits: conventional format (`feat:`, `fix:`, `docs:`)

## Environment Variables

All config via `DefaultConfig` in `config.py`. Key vars:
- `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT_NAME`
- `CONNECTIONS__SERVICE_CONNECTION__SETTINGS__*` (SDK auth)
- `PORT` (default 3978 local, 8000 Azure)
- `BOT_ENDPOINT` (public URL for inline images)
- Slash commands bypass AI and call tool functions directly
- File uploads use Teams consent card flow (download → validate → save)

