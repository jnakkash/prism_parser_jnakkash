"""Export the chat as one HTML file: prompts, replies, tables, charts and download lists."""

import asyncio

from chat_export import chat_html, markdown_html
from test_agent_output_claims import ai_agent  # noqa: F401
from test_fit_parameters import files  # noqa: F401
from test_hardening import bot  # noqa: F401
from test_library_bot_integration import _authorized, _command, _upload


def test_markdown_tables_become_html_and_all_text_is_escaped():
    html = markdown_html("## IC50\n\n| file | IC50 |\n|:--|--:|\n| a.prism | **0.1** |\n\n- one `x`\n<script>alert(1)</script>")
    assert "<h3>IC50</h3>" in html and "<th>file</th>" in html and "<td><b>0.1</b></td>" in html
    assert "<li>one <code>x</code></li>" in html
    assert "<script>" not in html and "&lt;script&gt;" in html
    page = chat_html([{"role": "user", "time": "t", "text": "<b>hi</b>"},
                      {"role": "bot", "time": "t", "images": [{"name": "c.png", "png": b"\x89PNG"}],
                       "downloads": ["a.csv"], "tools": ["plot()"]}], exported="now")
    assert "&lt;b&gt;hi&lt;/b&gt;" in page and "data:image/png;base64,iVBORw==" in page
    assert "<li>a.csv</li>" in page and "Tools run for this reply (1)" in page and "1 prompts" in page


def test_bot_exports_the_whole_chat_with_charts_and_tables(bot, ai_agent, files, monkeypatch):  # noqa: F811
    for path in files:
        _upload(bot, path)
    names = [p.name for p in files]

    def model(user_text, chat_history, tool_registry):
        if "export" in user_text:
            return tool_registry["export_chat"](), []
        tool_registry["build_data_table"](names)
        return tool_registry["plot_fit_parameters"](x="molecule", color_by="donor"), []

    monkeypatch.setattr(ai_agent, "process_message", model)
    asyncio.run(_command(bot, "jitter of IC50 by molecule <i>please</i>"))
    replies = asyncio.run(_command(bot, "export chat to html"))
    assert replies[0].startswith("**Chat exported**")
    card = replies[-1].attachments[0].content
    link = next(a for a in card["actions"] if a["title"].endswith(".html"))
    page = _authorized(link["url"]).read_text(encoding="utf-8")
    assert "jitter of IC50 by molecule &lt;i&gt;please&lt;/i&gt;" in page  # the prompt, escaped
    assert "Figure status: ok" in page and page.count("data:image/png;base64,") == 1  # reply and embedded chart
    assert "<table>" in page and "<th>filename</th>" in page  # the data-table preview the bot posted
    assert "prism_data_table.csv" in page and "prism_parameters_1.png" in page  # the download list
    assert "export chat to html" in page  # the export covers the chat up to the request
    again = asyncio.run(_command(bot, "/export-chat"))
    assert again[0].startswith("**Chat exported**")
