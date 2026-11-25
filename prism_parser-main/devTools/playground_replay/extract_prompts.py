"""Print the user's own messages from a Playground chat log, one per line."""
import re
import sys
from pathlib import Path

TIME = re.compile(r"^\d{1,2}:\d{2} [AP]M$")
lines = Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace").splitlines()
prompts, i = [], 0
while i < len(lines):
    if TIME.match(lines[i].strip()) and (i == 0 or lines[i - 1].strip() != "Test Bot"):
        text, i = [], i + 1
        while i < len(lines) and lines[i].strip() != "Test Bot" and not TIME.match(lines[i].strip()):
            text.append(lines[i].strip())
            i += 1
        message = " ".join(t for t in text if t)
        if message:
            prompts.append(message)
    else:
        i += 1
for number, prompt in enumerate(prompts, 1):
    print(f"{number}\t{prompt}")
