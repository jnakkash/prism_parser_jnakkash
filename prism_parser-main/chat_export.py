"""Export a chat as one self-contained HTML file: prompts, replies, tables, charts and download lists.

No bot dependency. ``entries`` is a list of dicts with ``role`` ("user" or "bot"), ``time`` and any of:
``text`` (markdown), ``title``, ``images`` ([{"name", "png": bytes}]), ``downloads`` ([names]), ``tools`` ([text]).
"""

import base64
import re
from html import escape

STYLE = """
body{font:15px/1.5 Segoe UI,Arial,sans-serif;margin:0;background:#f4f6f9;color:#00023D}
header{background:#00023D;color:#fff;padding:18px 28px}
header h1{font-size:20px;margin:0 0 4px}
header p{margin:0;opacity:.8;font-size:13px}
main{max-width:1100px;margin:0 auto;padding:20px 28px 60px}
.msg{margin:14px 0;padding:12px 16px;border-radius:8px;background:#fff;border-left:5px solid #51AEE2;overflow-x:auto}
.msg.user{background:#eaf5fc;border-left-color:#F9B104}
.who{font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.04em;opacity:.7;margin-bottom:4px}
table{border-collapse:collapse;margin:8px 0;font-size:13px}
th,td{border:1px solid #d5dbe3;padding:4px 9px;text-align:left;white-space:nowrap}
th{background:#00023D;color:#fff}
tr:nth-child(even) td{background:#f3f8fc}
pre{background:#0e1330;color:#e8ecf5;padding:10px 12px;border-radius:6px;overflow-x:auto;font-size:12.5px}
code{background:#eef1f5;padding:1px 4px;border-radius:3px;font-size:13px}
pre code{background:none;padding:0}
img{max-width:100%;height:auto;border:1px solid #d5dbe3;border-radius:6px;margin:6px 0;display:block}
.files{margin:6px 0 0;padding-left:20px}
details{margin-top:8px;font-size:12.5px;opacity:.85}
h2,h3,h4{margin:10px 0 4px}
"""


def _inline(text):
    """Escape one line, then apply bold, italic and inline code."""
    text = escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return re.sub(r"(?<![\w*])\*(?!\s)([^*]+?)\*(?![\w*])", r"<i>\1</i>", text)


def _cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def markdown_html(markdown):
    """The markdown the bot writes (headings, lists, pipe tables, code fences, bold) as HTML. All text is escaped."""
    lines, out, i, in_list = str(markdown).splitlines(), [], 0, False

    def close_list():
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            close_list()
            block, i = [], i + 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            out.append("<pre><code>" + escape("\n".join(block), quote=False) + "</code></pre>")
        elif line.lstrip().startswith("|") and i + 1 < len(lines) and re.fullmatch(r"[\s|:\-]+", lines[i + 1]) \
                and "-" in lines[i + 1]:
            close_list()
            out.append("<table><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in _cells(line)) + "</tr>")
            i += 2
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in _cells(lines[i])) + "</tr>")
                i += 1
            out.append("</table>")
            continue
        elif re.match(r"\s*([-*•]|\d+\.)\s+", line):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append("<li>" + _inline(re.sub(r"^\s*([-*•]|\d+\.)\s+", "", line)) + "</li>")
        elif line.startswith("#"):
            close_list()
            level = min(len(line) - len(line.lstrip("#")), 4)
            out.append(f"<h{level + 1}>{_inline(line.lstrip('#').strip())}</h{level + 1}>")
        elif not line.strip():
            close_list()
        else:
            close_list()
            out.append(f"<p>{_inline(line)}</p>")
        i += 1
    close_list()
    return "\n".join(out)


def chat_html(entries, title="Prism Parser chat", exported=""):
    """One HTML document for the whole chat. Images are embedded, so the file stands alone."""
    parts = []
    for entry in entries:
        role = "user" if entry.get("role") == "user" else "bot"
        body = []
        if entry.get("title"):
            body.append(f"<h4>{escape(str(entry['title']))}</h4>")
        if entry.get("text"):
            body.append(markdown_html(entry["text"]))
        for image in entry.get("images") or []:
            name = escape(str(image.get("name", "chart.png")))
            if image.get("png"):
                data = base64.b64encode(image["png"]).decode("ascii")
                body.append(f'<img alt="{name}" title="{name}" src="data:image/png;base64,{data}">')
            else:
                body.append(f"<p><i>Chart {name} was shown; its file is no longer available.</i></p>")
        if entry.get("downloads"):
            files = "".join(f"<li>{escape(str(name))}</li>" for name in entry["downloads"])
            body.append(f'<p><b>Files offered for download</b></p><ul class="files">{files}</ul>')
        if entry.get("tools"):
            calls = "".join(f"<li><code>{escape(str(call))}</code></li>" for call in entry["tools"])
            body.append(f"<details><summary>Tools run for this reply ({len(entry['tools'])})</summary>"
                        f"<ul>{calls}</ul></details>")
        who = "You" if role == "user" else "Prism Parser"
        parts.append(f'<div class="msg {role}"><div class="who">{who} · {escape(str(entry.get("time", "")))}</div>'
                     + "\n".join(body) + "</div>")
    prompts = sum(entry.get("role") == "user" for entry in entries)
    return (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><title>{escape(title)}</title>'
            f"<style>{STYLE}</style></head><body><header><h1>{escape(title)}</h1>"
            f"<p>Exported {escape(exported)} · {prompts} prompts · {len(entries)} messages</p></header>"
            f"<main>{''.join(parts)}</main></body></html>\n")
