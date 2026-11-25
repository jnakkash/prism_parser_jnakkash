---
name: add-prism-tool
description: 'Scaffold a new AI tool for the Prism Parser bot: generates the JSON schema, tool_* function, and TOOL_REGISTRY entry.'
---

# Add Prism Tool

Add a new function-calling tool to the Prism Parser bot. Given a tool name and description of what it should do, this skill generates all three required pieces and inserts them into the correct locations.

## Workflow

### 1. Gather Requirements

Ask the user for:
- **Tool name** (snake_case, e.g. `export_plots`) — this becomes the AI function name and the `tool_<name>` function name
- **Description** — one sentence describing what the tool does (used in the JSON schema)
- **Parameters** — list of parameters with name, type, description, and whether required
- **Return format** — what the markdown output should contain

### 2. Add JSON Schema to `ai_agent.py`

Open `ai_agent.py` and append a new entry to the `TOOLS` list (before the closing `]`). Follow this exact format:

```python
{
    "type": "function",
    "function": {
        "name": "<tool_name>",
        "description": "<description>",
        "parameters": {
            "type": "object",
            "properties": {
                "<param>": {
                    "type": "<type>",
                    "description": "<param_description>",
                }
            },
            "required": ["<required_params>"],
        },
    },
},
```

### 3. Add `tool_*` Function to `app.py`

Insert the function **before** the `TOOL_REGISTRY` dict (around line 1516). Rules:
- Name: `tool_<tool_name>`
- Return type: `str` (markdown-formatted)
- Use `_parse_file(filename)` to get a `PrismDoc` when the tool needs parsed data
- No SDK imports — tool functions must be pure data logic
- Use `pathlib.Path` for any file operations
- Type hints with `X | None` syntax

Example pattern:

```python
def tool_<name>(filename: str, <other_params>) -> str:
    """<Description>."""
    doc = _parse_file(filename)
    if not doc:
        return f"❌ File not found: {filename}"
    # ... business logic ...
    return f"## <Title>\n\n{result}"
```

### 4. Register in `TOOL_REGISTRY`

Add one entry to the `TOOL_REGISTRY` dict in `app.py`:

```python
TOOL_REGISTRY: dict[str, callable] = {
    # ... existing entries ...
    "<tool_name>": tool_<tool_name>,
}
```

### 5. Update System Prompt (if needed)

If the tool should be called for specific user intents, add routing guidance to the system prompt in `ai_agent.py` (`SYSTEM_PROMPT` variable).

### 6. Verify

- Confirm `TOOLS` list has correct JSON schema syntax
- Confirm `tool_*` function signature matches the schema parameters
- Confirm `TOOL_REGISTRY` key matches the schema `name` field exactly
- Run `python -c "from app import TOOL_REGISTRY; print(len(TOOL_REGISTRY))"` to verify import

## Files Modified

| File | What Changes |
|---|---|
| `ai_agent.py` | New entry in `TOOLS` list |
| `app.py` | New `tool_*` function + new `TOOL_REGISTRY` entry |

## Conventions

- Tool names are `snake_case` and match across all three locations
- Every tool returns a markdown string (never raw data structures)
- Tools that operate on a file take `filename: str` as the first parameter
- Error messages start with `❌`
- Success headers use `## Title` markdown format
