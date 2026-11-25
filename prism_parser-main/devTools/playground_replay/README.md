# Playground replay

Replays a user's typed prompts through the real Microsoft 365 Agents Playground, the local bot and the live model,
then writes a transcript that flags bad replies. Use it to test bot changes the way a user meets them.

Run each step from `prism_parser-main` in its own terminal. Use ports other than 3978/56150 if a bot or
Playground is already running.

```powershell
# 1. Bot, with a turn log and a private runtime folder
$env:PORT="3990"; $env:BOT_ENDPOINT="http://localhost:3990"; $env:PRISM_RUNTIME_ROOT="$env:TEMP\prism_replay\runtime"
python devTools\playground_replay\run_bot.py "$env:TEMP\prism_replay\bot.jsonl"

# 2. Playground pointed at that bot
agentsplayground start -e http://localhost:3990/api/messages -c msteams -p 56250

# 3. Prompts from a saved chat log, one per line
python devTools\playground_replay\extract_prompts.py "..\user_testing_logs\Test Bot2.txt" |
  ForEach-Object { ($_ -split "`t",2)[1] } | Set-Content "$env:TEMP\prism_replay\prompts.txt" -Encoding utf8

# 4. Type them into the Playground (headless Edge through Playwright) and report
python devTools\playground_replay\pg_drive.py "$env:TEMP\prism_replay\run" "$env:TEMP\prism_replay\prompts.txt" "$env:TEMP\prism_replay\bot.jsonl"
python devTools\playground_replay\pg_report.py "$env:TEMP\prism_replay\bot.jsonl" "$env:TEMP\prism_replay\run\results.jsonl" "$env:TEMP\prism_replay\report.md"
```

- `run_bot.py` starts the bot as `python app.py --local` does and logs each turn: tool calls, every activity sent, errors.
  `$env:PRISM_FILES_DIR="<folder>"` makes the bot read Prism files from that folder instead of `testing/`.
- `pg_drive.py` types each prompt, waits for the bot's turn to end, then counts what the chat shows: images that
  loaded, broken images, "not supported yet" attachments, download buttons. It saves a screenshot per turn.
  It prints each prompt verbatim before typing it (`PROMPT n/N: ...`). Set `$env:PG_HEADED="1"` to watch the browser.
- Every run ends with the bot's own `/export-chat` (`pg_drive.py` adds it when the prompts file does not end with it).
  The exported HTML is copied to the main checkout's `user_testing_logs/` as `prism_chat_<yyyymmdd-HHMM>_<label>.html`
  (label: `$env:PG_LABEL`, else the run folder name; folder: `$env:PG_LOG_DIR` overrides). If the export is missing,
  `pg_drive.py` exits with code 1 and the run does not count as logged. `run_bot.py` logs every file the bot writes
  (`"event": "output"`) so the export can be found.
- `pg_report.py` joins both into `report.md` and flags exceptions, tool errors, failed figures, images sent but not
  shown, and reply phrases such as "hit the limit" or "confirm groups".

Read the flagged turns and a sample of the others: a flag is a prompt to look, and an unflagged reply can still be wrong.
Restart the bot (fresh `PRISM_RUNTIME_ROOT`) between logs so one session's saved table rules do not leak into the next.
