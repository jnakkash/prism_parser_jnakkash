"""Type prompts into the Microsoft 365 Agents Playground and record what the chat shows.

Usage: python pg_drive.py <out_dir> <prompts.txt> [bot.jsonl] [playground_url]
The bot log (written by run_bot.py) tells when a turn has ended. Writes results.jsonl and a screenshot per turn.

Every run ends with the bot's own `/export-chat` (added when the prompts file does not end with it). The exported
HTML is copied to the main checkout's `user_testing_logs/` (override with PG_LOG_DIR) as
`prism_chat_<yyyymmdd-HHMM>_<label>.html`, label = PG_LABEL or the out_dir name. No export, exit code 1.
Each prompt is printed verbatim before it is typed. PG_HEADED=1 shows the browser window.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

EXPORT = "/export-chat"
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
prompts = [p.strip() for p in Path(sys.argv[2]).read_text(encoding="utf-8").splitlines() if p.strip()]
if not prompts or prompts[-1].lower() != EXPORT:
    prompts.append(EXPORT)
bot_log = Path(sys.argv[3]) if len(sys.argv) > 3 else out.parent / "bot.jsonl"
url = sys.argv[4] if len(sys.argv) > 4 else "http://localhost:56250"


def log_dir() -> Path:
    if os.environ.get("PG_LOG_DIR"):
        return Path(os.environ["PG_LOG_DIR"])
    git_dir = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=Path(__file__).parent,
                             capture_output=True, text=True, check=True).stdout.strip()
    return Path(git_dir).parent / "user_testing_logs"  # main checkout, also when run from a worktree


def save_export() -> Path:
    """Copy the HTML written by the last /export-chat turn into the testing log folder."""
    events = [json.loads(line) for line in bot_log.read_text(encoding="utf-8").splitlines() if line.strip()]
    starts = [i for i, e in enumerate(events) if e["event"] == "start" and e.get("text", "").lower() == EXPORT]
    if not starts:
        sys.exit(f"EXPORT FAILED: no {EXPORT} turn in {bot_log}")
    paths = [Path(e["path"]) for e in events[starts[-1]:] if e["event"] == "output"
             and re.fullmatch(r"prism_chat_.*\.html", Path(e["path"]).name)]
    if not paths or not paths[-1].is_file() or "<html" not in paths[-1].read_text(encoding="utf-8")[:2000].lower():
        sys.exit(f"EXPORT FAILED: {EXPORT} wrote no chat HTML (bot said: see {bot_log})")
    label = re.sub(r"[^A-Za-z0-9_-]+", "-", os.environ.get("PG_LABEL") or out.name).strip("-") or "run"
    target = log_dir() / f"prism_chat_{datetime.now():%Y%m%d-%H%M}_{label}.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(paths[-1], target)
    return target


def ends():
    if not bot_log.exists():
        return 0
    return sum('"event": "end"' in line for line in bot_log.read_text(encoding="utf-8").splitlines())


CHAT = """() => {
  const images = [...document.querySelectorAll('img')].filter(i => /plots|data:image/.test(i.src));
  const text = document.body.innerText;
  return {
    unsupported: (text.match(/is not supported yet/g) || []).length,
    unknown: (text.match(/unknown attachment type/g) || []).length,
    imagesShown: images.filter(i => i.complete && i.naturalWidth > 0).length,
    imagesBroken: images.filter(i => i.complete && i.naturalWidth === 0).length,
    downloadButtons: [...document.querySelectorAll('button, a')].filter(b => /\\.(csv|png|json)\\s*$/.test(b.innerText || '')).length,
    tail: text.slice(-1500),
  };
}"""

with sync_playwright() as p, (out / "results.jsonl").open("a", encoding="utf-8") as results:
    browser = p.chromium.launch(channel="msedge", headless=os.environ.get("PG_HEADED") != "1")
    page = browser.new_page(viewport={"width": 1500, "height": 1300})
    page.goto(url, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(4000)
    before = page.evaluate(CHAT)
    for number, prompt in enumerate(prompts, 1):
        print(f"PROMPT {number}/{len(prompts)}: {prompt}", flush=True)
        done, started = ends(), time.time()
        box = page.locator("[role=textbox]").last
        box.click()
        page.keyboard.insert_text(prompt)
        page.keyboard.press("Enter")
        while ends() == done and time.time() - started < 420:
            page.wait_for_timeout(1000)
        timed_out = ends() == done
        page.wait_for_timeout(5000)  # let cards and images load
        now = page.evaluate(CHAT)
        entry = {"n": number, "prompt": prompt, "seconds": round(time.time() - started), "timed_out": timed_out,
                 **{k: now[k] - before[k] for k in ("unsupported", "unknown", "imagesShown", "imagesBroken",
                                                    "downloadButtons")}}
        results.write(json.dumps(entry) + "\n"); results.flush()
        page.screenshot(path=str(out / f"turn{number:02d}.png"))
        print(json.dumps(entry)[:300], flush=True)
        before = now
    browser.close()
print(f"CHAT EXPORT saved: {save_export()}", flush=True)
