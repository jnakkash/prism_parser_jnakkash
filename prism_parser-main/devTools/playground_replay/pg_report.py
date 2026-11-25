"""Turn the bot's turn log into a readable transcript and flag known bad replies.

Usage: python pg_report.py <bot.jsonl> <results.jsonl> <out.md> [max_chars_per_reply]
"""
import json
import re
import sys
from pathlib import Path

events = [json.loads(line) for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if line.strip()]
shown = {}
if Path(sys.argv[2]).exists():
    shown = {json.loads(line)["n"]: json.loads(line)
             for line in Path(sys.argv[2]).read_text(encoding="utf-8").splitlines() if line.strip()}
limit = int(sys.argv[4]) if len(sys.argv) > 4 else 900

BAD = re.compile(
    r"hit the limit|Could not complete|did not acknowledge|too long to show|No such decision|requires confirmed|"
    r"Error executing|Unknown tool|not supported yet|Traceback|confirm groups|confirm exclusions|"
    r"Figure status: failed|cannot|can[’']t|unable|not available|not supported|If you want, I can", re.I)

turns, current = [], None
for event in events:
    if event["event"] == "start":
        current = {"text": event["text"], "t0": event["t"], "tools": [], "sends": [], "errors": []}
        turns.append(current)
    elif current is None:
        continue
    elif event["event"] in ("tool", "tool_error"):
        current["tools"].append(event)
    elif event["event"] == "send":
        current["sends"].append(event)
    elif event["event"] == "error":
        current["errors"].append(event["trace"])
    elif event["event"] == "end":
        current["seconds"] = round(event["t"] - current["t0"])

lines, flagged = [], 0
for number, turn in enumerate(turns, 1):
    browser = shown.get(number, {})
    texts = [s["text"] for s in turn["sends"] if s["kind"] == "text"]
    images = sum(len(s.get("images") or []) for s in turn["sends"])
    downloads = [d for s in turn["sends"] for d in (s.get("downloads") or [])]
    inline = [s for s in turn["sends"] if s["kind"] == "image/png"]
    flags = sorted({m.group(0).lower() for text in texts for m in BAD.finditer(text)})
    flags += [f"TOOL ERROR {t['tool']}" for t in turn["tools"] if t["event"] == "tool_error"]
    flags += [f"tool said: {m.group(0)}" for t in turn["tools"] if t["event"] == "tool"
              for m in [re.search(r"Error executing|failed|Unknown (field|column|filter)[^.]*|not found[^.]*|Invalid[^.]*",
                                  t.get("result", ""))] if m]
    if turn["errors"]:
        flags.append("EXCEPTION")
    if inline:
        flags.append("inline image/png attachment")
    if browser and (browser.get("unsupported") or browser.get("imagesBroken") or browser.get("timed_out")):
        flags.append(f"BROWSER unsupported={browser.get('unsupported')} broken={browser.get('imagesBroken')} "
                     f"timeout={browser.get('timed_out')}")
    if browser and images != browser.get("imagesShown", images):
        flags.append(f"BROWSER shows {browser.get('imagesShown')} of {images} images")
    flagged += bool(flags)
    lines.append(f"\n## {number}. USER: {turn['text'][:300]}")
    lines.append(f"*{turn.get('seconds', '?')}s | tools: "
                 + ("; ".join(f"{t['tool']}({json.dumps(t.get('args'))[:160]})" for t in turn["tools"]) or "none")
                 + f" | images sent {images}, shown {browser.get('imagesShown', '?')} | downloads: {', '.join(downloads) or 'none'}*")
    if flags:
        lines.append("**FLAGS:** " + " | ".join(flags))
    for text in texts:
        lines.append(text[:limit] + (" …" if len(text) > limit else ""))
    for trace in turn["errors"]:
        lines.append("```\n" + trace[-1200:] + "\n```")
lines.insert(0, f"# {len(turns)} turns, {flagged} flagged")
Path(sys.argv[3]).write_text("\n".join(lines), encoding="utf-8")
print(lines[0])
