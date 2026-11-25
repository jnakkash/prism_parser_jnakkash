import asyncio
import importlib
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from zipfile import ZipFile

import pytest

from prism_extractor import PrismParser


APP_ROOT = Path(__file__).resolve().parents[1]


def prism_file(path, extra=None):
    with ZipFile(path, "w") as archive:
        archive.writestr("document.json", '{"creator":"Synthetic"}')
        if extra:
            archive.writestr(*extra)
    return path


@pytest.fixture
def bot(monkeypatch, tmp_path):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    for key, value in (
        ("CLIENTID", "00000000-0000-0000-0000-000000000001"),
        ("TENANTID", "00000000-0000-0000-0000-000000000002"),
        ("CLIENTSECRET", "local-test"),
    ):
        monkeypatch.setenv("CONNECTIONS__SERVICE_CONNECTION__SETTINGS__" + key, value)
    app = importlib.import_module("app")
    cfg = app.DefaultConfig
    for key in ("UPLOAD_ROOT", "ARTIFACT_ROOT"):
        monkeypatch.setattr(cfg, key, tmp_path / key, raising=False)
    monkeypatch.setattr(cfg, "ASSET_SIGNING_KEY", b"test-key", raising=False)
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    monkeypatch.setattr(app, "PRISM_FILES_DIR", fixtures)
    monkeypatch.setattr(app, "EXPORT_DIR", tmp_path / "analysis_output", raising=False)
    return app


def test_tools_cannot_parse_absolute_or_relative_paths_outside_catalog(bot, tmp_path):
    outside = prism_file(tmp_path / "private.prism")
    for name in (str(outside), "../private.prism", r"..\private.prism"):
        assert "File not found" in bot.tool_parse_file(name)


def test_parse_file_extracts_archive_once(bot, tmp_path, monkeypatch):
    path = prism_file(tmp_path / "summary.prism")
    original = PrismParser.parse
    calls = []

    def parse(self):
        calls.append(self.prism_file)
        return original(self)

    monkeypatch.setattr(PrismParser, "parse", parse)
    assert bot._parse_file(path)[2]["creator"] == "Synthetic"
    assert calls == [path]


def test_metadata_tool_displays_preserved_document_extras(bot, sample_prism):
    (bot.PRISM_FILES_DIR / sample_prism.name).write_bytes(sample_prism.read_bytes())
    reply = bot.tool_get_metadata(sample_prism.name)
    assert "labNote" in reply
    assert "QA-LOT-71" in reply


def test_wide_export_preserves_real_x_values_with_replicate_headers(bot, sample_prism):
    import pandas as pd

    (bot.PRISM_FILES_DIR / sample_prism.name).write_bytes(sample_prism.read_bytes())
    bot.tool_export_data(sample_prism.name)
    table = pd.read_csv(
        bot.EXPORT_DIR / "Demo_measurements.csv", header=[0, 1], index_col=0
    )
    assert table.index.name == "XData"
    assert table.index.tolist() == [1, 2]
    assert table.to_numpy().tolist() == [[3, 4], [5, 6]]


def test_full_analysis_preserves_the_analysis_title(bot, sample_prism):
    path = bot.PRISM_FILES_DIR / sample_prism.name
    path.write_bytes(sample_prism.read_bytes())
    with ZipFile(path, "a") as archive:
        archive.writestr("analyses/fit/parameters.json", "{}")
        archive.writestr("analyses/fit/sheet.json", '{"title":"Demo analysis with a long title"}')
    assert "Demo analysis with a long title" in bot.tool_analyze_file(path.name)


def test_unsafe_zip_member_is_rejected(tmp_path):
    path = prism_file(tmp_path / "unsafe.prism", ("../outside", "unsafe"))
    with pytest.raises(ValueError, match="(?i)unsafe"):
        PrismParser(str(path)).parse()


def test_archive_expanded_size_budget(tmp_path, monkeypatch):
    from prism_extractor.extractors import base

    monkeypatch.setattr(base, "MAX_EXPANDED_BYTES", 80, raising=False)
    path = prism_file(tmp_path / "large.prism", ("large.txt", "x" * 100))
    with pytest.raises(ValueError, match="(?i)expanded"):
        PrismParser(str(path)).parse()


def test_legacy_pzf_reports_unsupported_format(tmp_path):
    path = tmp_path / "legacy.pzf"
    path.write_bytes(b"legacy-format")
    with pytest.raises(ValueError, match="(?i)legacy.*pzf"):
        PrismParser(str(path)).parse()


def test_deployment_zip_excludes_local_prism_data(tmp_path):
    (tmp_path / "testing").mkdir()
    (tmp_path / "requirements.txt").write_text("pandas>=1.5\n", encoding="utf-8")
    (tmp_path / "LICENSE").write_bytes((APP_ROOT / "LICENSE").read_bytes())
    for name in (
        "app.py", "ai_agent.py", "bot_storage.py", "figure_store.py", "figure_cards.py", "figure_actions.py", "file_auth.py", "bot_analysis_workflow.py",
        "bot_workflow_outputs.py", "chat_export.py", "intent.py", "tool_evidence.py", "config.py",
        "start_server.py", "startup.sh", "pyproject.toml", "README.md",
    ):
        (tmp_path / name).write_text("pass\n", encoding="utf-8")
    (tmp_path / "prism_extractor").mkdir()
    (tmp_path / "prism_extractor/__init__.py").touch()
    prism_file(tmp_path / "testing" / "private.prism")
    prism_file(tmp_path / "private.PRISM")
    subprocess.run([sys.executable, str(APP_ROOT / "devTools/build_zip.py")],
                   cwd=tmp_path, check=True, capture_output=True)
    with ZipFile(tmp_path / "devTools/build/deploy.zip") as archive:
        assert "app.py" in archive.namelist()
        assert {"bot_analysis_workflow.py", "bot_workflow_outputs.py", "chat_export.py", "intent.py",
                "tool_evidence.py"} <= set(archive.namelist())
        assert archive.read("LICENSE") == (APP_ROOT / "LICENSE").read_bytes()
        assert not any(n.lower().endswith(".prism") for n in archive.namelist())


def test_model_content_tracing_defaults_off(bot, monkeypatch):
    monkeypatch.delenv("OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", raising=False)
    import os

    importlib.import_module("ai_agent")
    assert os.environ["OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"] == "false"


def test_parallel_turn_exports_are_isolated_and_download_links_are_signed(bot, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer
    from microsoft_agents.activity import Activity
    from microsoft_agents.hosting.core import AgentAuthConfiguration
    import start_server

    prism_file(bot.PRISM_FILES_DIR / "shared.prism")
    applications = []
    monkeypatch.setattr(start_server, "run_app", lambda app, **_: applications.append(app))
    start_server.start_server(bot.AGENT_APP, AgentAuthConfiguration(anonymous_allowed=True))

    async def exercise():
        started = asyncio.Event()
        finished = asyncio.Event()
        async with TestClient(TestServer(applications[0])) as client:
            def make_turn(user):
                activity = Activity.model_validate({
                    "type": "message", "text": "/export shared.prism",
                    "serviceUrl": "http://127.0.0.1",
                    "channelId": "msteams", "conversation": {"id": "same-chat"},
                    "from": {"id": user}, "recipient": {"id": "bot"},
                })
                messages = []

                async def send(message):
                    messages.append(message)
                    if isinstance(message, str) and user == "first":
                        started.set()
                        await finished.wait()

                return SimpleNamespace(activity=activity, send_activity=send), messages

            first, first_replies = make_turn("first")
            second, second_replies = make_turn("second")
            first_task = asyncio.create_task(bot.on_message(first, None))
            await asyncio.wait_for(started.wait(), timeout=10)
            try:
                await bot.on_message(second, None)
            finally:
                finished.set()
            await first_task

            def get_link(replies):
                cards = [r for r in replies if not isinstance(r, str)]
                assert len(cards) == 1
                return cards[0].attachments[0].content["actions"][0]["url"]

            links = [urlsplit(get_link(replies)) for replies in (first_replies, second_replies)]
            assert links[0].path != links[1].path
            for link in links:
                assert (await client.get(link.path + "?" + link.query)).status == 200
                assert (await client.get(link.path)).status == 403
                assert (await client.get(link.path + "?" + link.query + "x")).status == 403
            with monkeypatch.context() as expired:
                import bot_storage

                future = time.time() + bot.DefaultConfig.ASSET_TTL_SECONDS + 1
                expired.setattr(bot_storage.time, "time", lambda: future)
                assert (await client.get(links[0].path + "?" + links[0].query)).status == 403
            assert (await client.get("/exports/summary.json")).status == 404

    asyncio.run(exercise())


def test_turn_uploads_are_private_and_chunk_limit_preserves_previous_file(
    bot, sample_prism, monkeypatch,
):
    from aiohttp import web
    from aiohttp.test_utils import TestServer
    from microsoft_agents.activity import Activity

    payload = sample_prism.read_bytes()
    monkeypatch.setattr(bot.DefaultConfig, "ALLOW_LOOPBACK_UPLOADS", True)
    monkeypatch.setattr(bot, "MAX_FILE_SIZE", len(payload))

    async def serve(request):
        response = web.StreamResponse()
        response.enable_chunked_encoding()
        await response.prepare(request)
        await response.write(payload)
        if request.path == "/oversize":
            await response.write(b"x")
        return response

    async def exercise():
        files = web.Application()
        files.router.add_get("/{mode}", serve)
        async with TestServer(files) as source:
            async def turn(user, text, mode=None):
                activity = {
                    "type": "message", "text": text, "channelId": "msteams",
                    "serviceUrl": "http://127.0.0.1", "conversation": {"id": "chat"},
                    "from": {"id": user}, "recipient": {"id": "bot"},
                }
                if mode:
                    activity["attachments"] = [{
                        "contentType": "application/vnd.microsoft.teams.file.download.info",
                        "name": "private.prism",
                        "content": {"downloadUrl": str(source.make_url("/" + mode))},
                    }]
                messages = []

                async def send(message):
                    messages.append(message)

                await bot.on_message(SimpleNamespace(
                    activity=Activity.model_validate(activity), send_activity=send,
                ), None)
                return "\n".join(messages)

            assert "Synthetic fixture" in await turn("owner", "/info private.prism", "good")
            assert "File not found" in await turn("other", "/info private.prism")
            assert "Could not process" in await turn("owner", "/info private.prism", "oversize")
            assert "Synthetic fixture" in await turn("owner", "/info private.prism")
            assert len(list(bot.DefaultConfig.UPLOAD_ROOT.glob("*/*"))) == 1

    asyncio.run(exercise())


def test_bot_framework_activity_delivers_a_working_export_link(
    bot, sample_prism, monkeypatch,
):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from microsoft_agents.hosting.core import AgentAuthConfiguration
    import start_server

    (bot.PRISM_FILES_DIR / sample_prism.name).write_bytes(sample_prism.read_bytes())
    applications = []
    monkeypatch.setattr(start_server, "run_app", lambda app, **_: applications.append(app))
    start_server.start_server(bot.AGENT_APP, AgentAuthConfiguration(anonymous_allowed=True))

    async def exercise():
        received = asyncio.Queue()

        async def receive(request):
            await received.put(await request.json())
            return web.json_response({"id": "captured-reply"}, status=201)

        connector = web.Application()
        connector.router.add_post("/v3/conversations/{tail:.*}", receive)
        async with TestServer(connector) as service:
            async with TestClient(TestServer(applications[0])) as client:
                response = await client.post("/api/messages", json={
                    "id": "request-id", "type": "message",
                    "text": "/export sample.prism", "channelId": "msteams",
                    "serviceUrl": str(service.make_url("/")),
                    "conversation": {"id": "chat"},
                    "from": {"id": "user"}, "recipient": {"id": "bot"},
                })
                assert response.status in {200, 202}
                card = None
                for _ in range(3):
                    reply = await asyncio.wait_for(received.get(), timeout=10)
                    if reply.get("attachments"):
                        card = reply["attachments"][0]["content"]
                        break
                assert card is not None
                for action in card["actions"]:
                    url = urlsplit(action["url"])
                    file = await client.get(url.path + "?" + url.query)
                    assert file.status == 200
                    if url.path.endswith(".csv"):
                        assert "Signal" in await file.text()
                assert len(card["actions"]) == 2

    asyncio.run(exercise())


EXPIRED_PAGE = (
    "<p>This download link has expired. Click <b>Refresh downloads</b> "
    "on the figure card in Teams.</p>"
)


def _download_app(bot, monkeypatch):
    from microsoft_agents.hosting.core import AgentAuthConfiguration
    import start_server

    applications = []
    monkeypatch.setattr(start_server, "run_app", lambda app, **_: applications.append(app))
    start_server.start_server(bot.AGENT_APP, AgentAuthConfiguration(anonymous_allowed=True))
    return applications[0]


def _signed(bot, route, name, body=b"x"):
    import bot_storage

    turn = "a" * 32
    folder = bot.DefaultConfig.ARTIFACT_ROOT / turn
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(body)
    return urlsplit(bot_storage.asset_url(route, turn, name))


@pytest.mark.parametrize("name,route,mime", [
    ("f.png", "plots", "image/png"),
    ("f.png", "exports", "image/png"),
    ("f.svg", "exports", "image/svg+xml"),
    ("f.pdf", "exports", "application/pdf"),
    ("f.csv", "exports", "text/csv; charset=utf-8"),
    ("f.json", "exports", "application/json"),
])
def test_export_headers(bot, monkeypatch, name, route, mime):
    from aiohttp.test_utils import TestClient, TestServer

    app = _download_app(bot, monkeypatch)
    link = _signed(bot, route, name)

    async def exercise():
        async with TestClient(TestServer(app)) as client:
            response = await client.get(link.path + "?" + link.query)
            assert response.status == 200
            assert response.headers["Content-Type"] == mime
            assert response.headers["X-Content-Type-Options"] == "nosniff"
            assert response.headers["Content-Security-Policy"] == "sandbox"
            assert ("attachment" in response.headers.get("Content-Disposition", "")) == (route == "exports")

    asyncio.run(exercise())


def test_expired_link_page(bot, monkeypatch):
    import bot_storage
    from aiohttp.test_utils import TestClient, TestServer

    app = _download_app(bot, monkeypatch)
    link = _signed(bot, "exports", "f.csv")

    async def exercise():
        async with TestClient(TestServer(app)) as client:
            future = time.time() + bot.DefaultConfig.ASSET_TTL_SECONDS + 1
            with monkeypatch.context() as expired:
                expired.setattr(bot_storage.time, "time", lambda: future)
                response = await client.get(link.path + "?" + link.query)
            assert response.status == 403
            assert response.headers["Content-Type"].startswith("text/html")
            assert response.headers["X-Content-Type-Options"] == "nosniff"
            assert response.headers["Content-Security-Policy"] == "sandbox"
            assert await response.text() == EXPIRED_PAGE

    asyncio.run(exercise())


def test_tampered_sig_page(bot, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer

    app = _download_app(bot, monkeypatch)
    link = _signed(bot, "exports", "f.csv")
    missing = link.path.replace("f.csv", "gone.csv")  # signature of f.csv, file absent

    async def exercise():
        async with TestClient(TestServer(app)) as client:
            for url in (
                link.path + "?" + link.query + "x",
                link.path,
                missing + "?" + link.query,  # wrong name for the signature: 403, not 404
            ):
                response = await client.get(url)
                assert response.status == 403
                assert await response.text() == EXPIRED_PAGE
                assert response.headers["Content-Security-Policy"] == "sandbox"

    asyncio.run(exercise())


def test_valid_signature_missing_file_is_404(bot, monkeypatch):
    import bot_storage
    from aiohttp.test_utils import TestClient, TestServer

    app = _download_app(bot, monkeypatch)
    link = urlsplit(bot_storage.asset_url("exports", "b" * 32, "none.csv"))

    async def exercise():
        async with TestClient(TestServer(app)) as client:
            assert (await client.get(link.path + "?" + link.query)).status == 404

    asyncio.run(exercise())
