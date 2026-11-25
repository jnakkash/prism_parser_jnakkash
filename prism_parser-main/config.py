"""
Configuration for the Prism Parser Agent.
==========================================

This module centralises every runtime setting the bot needs into a single
class (DefaultConfig).  All values are read from **environment variables**
so that the same code works locally and on Azure without modification.

Sources of environment variables:
  - LOCAL DEV : a .env file in the project root (loaded by the SDK or a
                dotenv helper before this module is imported).
  - AZURE     : App Service  →  Settings →  Application Settings.  Each
                key/value pair is injected as an OS-level env var when the
                container starts.

The naming convention for the Microsoft 365 Agents SDK connection settings
follows the pattern:
    CONNECTIONS__SERVICE_CONNECTION__SETTINGS__<FIELD>
This mirrors the nested JSON structure the SDK uses internally:
    { "Connections": { "ServiceConnection": { "Settings": { "<FIELD>": "..." } } } }
The double-underscore (__) is the standard separator for hierarchical
configuration keys in .NET / Python SDK settings.

No secrets are hard-coded — every credential comes from the environment.

Architectural Notes
-------------------
- **12-Factor App Principle (Factor III: Config):** This module follows the
  12-Factor App methodology by storing configuration in the environment.
  This means the same Docker image or code artifact can run in dev, staging,
  and production — only the environment variables change.

- **Class-level attributes vs __init__:** Using class-level attributes
  (evaluated at import time) rather than instance attributes means you
  access config as ``DefaultConfig.PORT`` without creating an object.
  This is the simplest pattern for read-only config.  If you needed
  per-request config or dynamic reloading, you'd switch to instance
  attributes or a config service.

- **Default values:** Every ``os.environ.get()`` call has a sensible
  default so the app starts even when env vars are missing.  The Azure
  OpenAI defaults are empty strings — the app starts but the AI agent
  will raise RuntimeError on first use (see ai_agent.py _get_client()).

Consumers
---------
- ``ai_agent.py``: reads AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY,
  AZURE_OPENAI_DEPLOYMENT_NAME, AZURE_OPENAI_API_VERSION to create the
  AzureOpenAI client.
- ``app.py``: reads BOT_ENDPOINT to construct absolute URLs for inline
  plot images served by the bot's own HTTP server.
- ``start_server.py``: reads PORT (indirectly via app.py) for the aiohttp
  server bind address.
"""

import os  # Standard library — used solely for os.environ lookups.
import secrets
import sys
from pathlib import Path


class DefaultConfig:
    """Bot configuration — reads from environment variables.

    Attributes
    ----------
    PORT : int
        TCP port the aiohttp web server listens on.
        Default 3978 matches the Bot Framework Emulator convention.
    APP_ID : str
        The Azure AD application (client) ID registered for this bot.
        Used by the CloudAdapter to validate inbound tokens.
    APP_PASSWORD : str
        The client secret associated with APP_ID.
        Needed for outbound token acquisition when the bot replies.
    APP_TENANT_ID : str
        Azure AD tenant ID.  Empty string means multi-tenant mode
        (any Microsoft 365 tenant can talk to this bot).
    """

    # ── Server ────────────────────────────────────────────────────────
    # The port aiohttp will bind to.  Azure App Service sets PORT=8000
    # by default; locally we fall back to 3978 (Bot Framework default).
    PORT = int(os.environ.get("PORT", 3978))
    _runtime = Path(os.environ.get("PRISM_RUNTIME_ROOT", Path(__file__).parent / ".prism_runtime"))
    ARTIFACT_ROOT = _runtime / "artifacts"
    UPLOAD_ROOT = _runtime / "uploads"
    ASSET_SIGNING_KEY = (
        os.environ["PRISM_ASSET_SIGNING_KEY"].encode()
        if os.environ.get("PRISM_ASSET_SIGNING_KEY")
        else secrets.token_bytes(32)
    )
    ASSET_TTL_SECONDS = 15 * 60
    FIGURE_RETENTION_DAYS = int(os.environ.get("FIGURE_RETENTION_DAYS", 30))
    ENABLE_FIGURE_CARD_ACTIONS = os.environ.get("ENABLE_FIGURE_CARD_ACTIONS", "true").strip().lower() not in (
        "0", "false", "no", "off")
    ALLOW_LOOPBACK_UPLOADS = "--local" in sys.argv

    # ── Microsoft 365 Agents SDK / Bot Framework credentials ─────────
    # These three env vars authenticate the bot with Azure AD so it can
    # receive and send messages through the Bot Framework channel.

    # Client (application) ID — uniquely identifies this bot registration .
    APP_ID = os.environ.get(
        "CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID", ""
    )

    # Client secret — proves the bot's identity when acquiring tokens.
    APP_PASSWORD = os.environ.get(
        "CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTSECRET", ""
    )

    # Tenant ID — scopes the bot to a specific Azure AD tenant.
    # An empty string ("") means the bot accepts tokens from *any* tenant.
    APP_TENANT_ID = os.environ.get(
        "CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID", ""
    )

    # ── Bot Endpoint ──────────────────────────────────────────────────
    # The public-facing base URL of this bot.  Required so the bot can
    # construct absolute URLs for images served from its own web server.
    # LOCAL DEV : leave empty → defaults to http://localhost:<PORT>.
    # AZURE     : auto-detected from WEBSITE_HOSTNAME env var set by App Service.
    # DEV TUNNEL: set to your tunnel URL (e.g. https://xxxx.devtunnels.ms).
    #
    # Fallback chain:
    #   1. BOT_ENDPOINT env var (explicit override — always wins)
    #   2. https://{WEBSITE_HOSTNAME} (auto-detected on Azure App Service)
    #   3. http://localhost:{PORT} (local development)
    _website_hostname = os.environ.get("WEBSITE_HOSTNAME", "")
    BOT_ENDPOINT = os.environ.get(
        "BOT_ENDPOINT",
        f"https://{_website_hostname}" if _website_hostname else f"http://localhost:{PORT}",
    )

    # ── Azure OpenAI ──────────────────────────────────────────────────    # These four settings configure the Azure OpenAI client in ai_agent.py.
    # Unlike the Bot Framework credentials above (which use the SDK's nested
    # naming convention), these use simple flat env var names because they
    # are consumed directly by our code, not by the Microsoft SDK.
    #
    # AZURE_OPENAI_ENDPOINT: The base URL of your Azure OpenAI resource.
    #   Format: https://<resource-name>.openai.azure.com/
    #   Find it: Azure Portal → your OpenAI resource → Keys and Endpoint.
    #
    # AZURE_OPENAI_API_KEY: One of the two API keys for your resource.
    #   Security note: In production, prefer Managed Identity (DefaultAzureCredential)
    #   over API keys.  API keys are used here for simplicity during development.
    #
    # AZURE_OPENAI_DEPLOYMENT_NAME: The name you gave your model deployment
    #   in Azure OpenAI Studio.  This is NOT the model name ("gpt-5.4") but
    #   the deployment name you chose (which might also be "gpt-5.4" or
    #   "my-gpt54-deployment" or anything else).  Default: "gpt-5.6-sol".
    #
    # AZURE_OPENAI_API_VERSION: The REST API version string.  Azure OpenAI
    #   uses date-based versioning (YYYY-MM-DD-preview or YYYY-MM-DD for GA).
    #   New features (like structured outputs or image generation) appear in
    #   preview versions first.  Default: "2025-04-01-preview" which supports
    #   function calling, vision, and JSON mode.
    AZURE_OPENAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT", "")
    AZURE_OPENAI_API_KEY = os.environ.get("AZURE_OPENAI_API_KEY", "")
    AZURE_OPENAI_DEPLOYMENT_NAME = os.environ.get("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-5.6-sol")
    AZURE_OPENAI_API_VERSION = os.environ.get("AZURE_OPENAI_API_VERSION", "2025-04-01-preview")
