"""Start the real bot (as `python app.py --local` does) and log every turn to a JSONL file.

Usage (from prism_parser-main): python run_bot.py <log.jsonl>
Each line: turn start, each tool call, each activity the bot sent, turn end or error.
"""
import json
import os
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, ".")
LOG = Path(sys.argv[1])
LOG.parent.mkdir(parents=True, exist_ok=True)

import app as bot  # noqa: E402
from microsoft_agents.hosting.core import AgentAuthConfiguration  # noqa: E402

if os.environ.get("PRISM_FILES_DIR"):  # read Prism files from another folder (read at call time by app)
    bot.PRISM_FILES_DIR = Path(os.environ["PRISM_FILES_DIR"])


def record(**entry):
    with LOG.open("a", encoding="utf-8") as output:
        output.write(json.dumps({"t": round(time.time(), 1), **entry}, default=str) + "\n")


for name, tool in list(bot.TOOL_REGISTRY.items()):
    def logged(*args, _name=name, _tool=tool, **kwargs):
        started = time.time()
        try:
            result = _tool(*args, **kwargs)
        except Exception as exc:
            record(event="tool_error", tool=_name, args=kwargs, error=repr(exc))
            raise
        record(event="tool", tool=_name, args=kwargs, seconds=round(time.time() - started, 1),
               result=str(result)[:1500])
        return result
    bot.TOOL_REGISTRY[name] = logged

output_path = bot._output_path


def logged_output_path(*args, **kwargs):  # pg_drive.py finds the /export-chat HTML through this event
    path = output_path(*args, **kwargs)
    record(event="output", path=str(path))
    return path


bot._output_path = logged_output_path
handle = bot._handle_message


async def traced(context):
    text = (context.activity.text or "").strip()
    record(event="start", text=text)
    send = context.send_activity

    async def sending(activity):
        if isinstance(activity, str):
            record(event="send", kind="text", text=activity[:4000])
        else:
            for attachment in activity.attachments or []:
                content = attachment.content if isinstance(attachment.content, dict) else {}
                record(event="send", kind=attachment.content_type, name=attachment.name,
                       images=[b.get("url", "")[:200] for b in content.get("body", []) if b.get("type") == "Image"],
                       downloads=[a.get("title") for a in content.get("actions", [])])
        return await send(activity)

    context.send_activity = sending
    try:
        await handle(context)
    except Exception:
        record(event="error", trace=traceback.format_exc()[-3000:])
        raise
    finally:
        record(event="end", text=text)


bot._handle_message = traced
bot.start_server(bot.AGENT_APP, AgentAuthConfiguration(anonymous_allowed=True))
