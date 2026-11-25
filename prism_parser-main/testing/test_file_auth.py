import asyncio
import logging
from types import SimpleNamespace

import pytest

from test_hardening import bot  # noqa: F401  (fixture)
from test_library_bot_integration import _context
import aiohttp as bot_aiohttp
import file_auth

REAL_FILE_TOKEN = file_auth.file_token

SECRET = "tok-SECRET-123"
HTTPS = "https://contoso.sharepoint.com/personal/u/doc.prism"
TEMPAUTH = HTTPS + "?tempauth=SIGNEDVALUE&x=1"


class FakeSession:
    seen = []
    payload = b""
    status = 200

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    def get(self, url, **kwargs):
        FakeSession.seen.append((url, kwargs))
        payload = FakeSession.payload

        class Response:
            content_length = len(payload)

            def raise_for_status(self):
                if FakeSession.status >= 400:
                    raise bot_aiohttp.ClientResponseError(None, (), status=FakeSession.status)

            class content:
                @staticmethod
                async def iter_chunked(n):
                    yield payload

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

        return Response()


@pytest.fixture
def download(bot, sample_prism, monkeypatch):
    FakeSession.seen = []
    FakeSession.status = 200
    FakeSession.payload = sample_prism.read_bytes()
    monkeypatch.setattr(bot.aiohttp, "ClientSession", FakeSession)
    ctx, _ = _context("owner", "")
    turn = bot.TurnFiles(bot.turn_owner(ctx.activity))
    reset = bot.turn_files.set(turn)

    def run(url, token, tenant_in_content=None, tenant_id=None, channel="msteams"):
        calls = []

        async def fake_token(u, t):
            calls.append((u, t))
            return token

        monkeypatch.setattr(bot.file_auth, "file_token", fake_token)
        content = {"downloadUrl": url}
        if tenant_in_content:
            content["tenantId"] = tenant_in_content
        att = SimpleNamespace(name="a.prism", content=content)
        result = asyncio.run(bot._download_teams_attachment(att, tenant_id, channel))
        return result, calls

    yield run
    bot.turn_files.reset(reset)  # a leaked turn redirects later tools' exports


def _headers():
    return FakeSession.seen[-1][1].get("headers") or {}


def test_bearer_sent(download):
    result, _ = download(TEMPAUTH, SECRET)
    assert result is not None
    assert _headers() == {"Authorization": f"Bearer {SECRET}"}


def test_tempauth_fallback(download):
    result, _ = download(TEMPAUTH, None)
    assert result is not None
    assert "Authorization" not in _headers()


def test_no_token_no_tempauth_rejected(download, bot):
    result, _ = download(HTTPS, None)
    assert result is bot.AUTH_REJECTED
    assert FakeSession.seen == []


def test_401_from_file_host_is_auth_rejected(download, bot, caplog):
    FakeSession.status = 401
    caplog.set_level(logging.DEBUG)
    result, _ = download(TEMPAUTH, SECRET)
    assert result is bot.AUTH_REJECTED
    assert SECRET not in caplog.text and "SIGNEDVALUE" not in caplog.text


def test_auth_message_shown_to_user(bot, monkeypatch):
    async def rejected(att, tenant_id=None, channel_id=None):
        return bot.AUTH_REJECTED

    monkeypatch.setattr(bot, "_download_teams_attachment", rejected)
    ctx, replies = _context("u", "", attachments=[{
        "name": "a.prism", "contentType": bot.TEAMS_FILE_DOWNLOAD_CONTENT_TYPE}])
    asyncio.run(bot.on_message(ctx, None))
    assert "a.prism (Prism is not authorised to download this file; ask the bot administrator)" in " ".join(map(str, replies))


def test_non_teams_channel_gets_no_token(download):
    result, calls = download(TEMPAUTH, SECRET, channel="webchat")
    assert calls == []
    assert "Authorization" not in _headers()
    assert result is not None


def test_tenant_from_attachment(download):
    _, calls = download(TEMPAUTH, None, tenant_in_content="att-tenant", tenant_id="act-tenant")
    assert calls == [(TEMPAUTH, "att-tenant")]
    _, calls = download(TEMPAUTH, None, tenant_id="act-tenant")
    assert calls == [(TEMPAUTH, "act-tenant")]


def test_token_not_logged(download, bot, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    download(TEMPAUTH, SECRET)
    # failing token provider: only the exception type is logged
    import file_auth

    class Boom:
        async def get_access_token(self, *a, **k):
            raise ValueError(f"bad {SECRET} {TEMPAUTH}")

    monkeypatch.setattr(file_auth, "CONNECTION_MANAGER",
                        SimpleNamespace(get_default_connection=lambda: Boom()))
    monkeypatch.setattr("sys.argv", ["app.py"])
    assert asyncio.run(REAL_FILE_TOKEN(TEMPAUTH, "t")) is None
    text = caplog.text
    assert SECRET not in text and "SIGNEDVALUE" not in text and "contoso.sharepoint.com/personal" not in text
    assert "ValueError" in text


def test_file_token_requests_host_scope(monkeypatch):
    import file_auth
    got = {}

    class Conn:
        async def get_access_token(self, resource, scopes, force_refresh=False):
            got.update(resource=resource, scopes=scopes)
            return SECRET

    monkeypatch.setattr(file_auth, "CONNECTION_MANAGER",
                        SimpleNamespace(get_default_connection=lambda: Conn()))
    monkeypatch.setattr("sys.argv", ["app.py"])
    assert asyncio.run(REAL_FILE_TOKEN(TEMPAUTH, None)) == SECRET
    assert got == {"resource": "https://contoso.sharepoint.com",
                   "scopes": ["https://contoso.sharepoint.com/.default"]}


@pytest.mark.parametrize("argv,url", [(["app.py", "--local"], HTTPS), (["app.py"], "http://127.0.0.1:1/x")])
def test_file_token_none_locally_or_without_https(monkeypatch, argv, url):
    import file_auth
    monkeypatch.setattr("sys.argv", argv)
    monkeypatch.setattr(file_auth, "CONNECTION_MANAGER", None)
    assert asyncio.run(REAL_FILE_TOKEN(url, None)) is None


def test_client_secret_warning(caplog):
    import file_auth
    secret = SimpleNamespace(get_default_connection_configuration=lambda: SimpleNamespace(AUTH_TYPE="ClientSecret"))
    cert = SimpleNamespace(get_default_connection_configuration=lambda: SimpleNamespace(AUTH_TYPE="certificate"))
    with caplog.at_level(logging.WARNING):
        file_auth.warn_if_client_secret(cert)
        assert caplog.text == ""
        file_auth.warn_if_client_secret(secret)
    assert "File downloads need a certificate, FIC or managed identity by 2027-03-01." in caplog.text
