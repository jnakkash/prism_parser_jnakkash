# start_server.py
"""
HTTP Server Bootstrap for the Prism Parser Agent
=================================================

This module creates and starts the **aiohttp** web server that exposes the
bot's single HTTP endpoint (POST /api/messages).  It is the process entry
point when the application runs — either locally for development or inside
an Azure App Service container in production.

Responsibilities:
  1. Build an aiohttp Application with JWT authorisation middleware so that
     only messages signed by the Azure Bot Service are accepted.
  2. Register the POST route that the Bot Framework channel calls to
     deliver inbound Activities (messages, conversation updates, etc.).
  3. Register a companion GET route that returns 200 OK — useful as a
     lightweight health-check endpoint for Azure App Service or a load
     balancer.
  4. Inject the agent application, its adapter, and the auth configuration
     into the aiohttp app dict so the request handler can access them.
  5. Start listening on the configured PORT (default 3978).

Call chain at startup:
  app.py  →  start_server(AGENT_APP, auth_config)
                │
                ├── builds aiohttp Application
                ├── mounts JWT middleware
                ├── registers POST /api/messages  →  entry_point()
                ├── registers GET  /api/messages  →  200 OK (health-check)
                └── run_app(...) — blocks forever, serving requests.

Note 1: Why a Separate File?
----------------------------
Separating server bootstrap from business logic (app.py) follows the
**Separation of Concerns** principle.  app.py defines WHAT the bot does
(handlers, tools, AI logic).  This file defines HOW the bot is hosted
(HTTP server, middleware, routes, port binding).  This lets you swap
hosting strategies (e.g., add WebSocket support, switch to FastAPI)
without touching business logic.

Note 2: aiohttp vs Flask/FastAPI
--------------------------------
aiohttp is used here because the Microsoft 365 Agents SDK provides
built-in aiohttp middleware and helpers (jwt_authorization_middleware,
start_agent_process).  While Flask or FastAPI could work, you'd need
to write your own JWT validation and Activity deserialization.  aiohttp
also supports async natively, which matters when the bot is waiting on
Azure OpenAI API calls — the event loop can handle other requests
meanwhile.
"""

from os import environ  # Read the PORT env var for the listening port.
from pathlib import Path  # Used for plot image serving.

# Note 3: Microsoft 365 Agents SDK Imports
# The SDK provides three key pieces for hosting a bot on aiohttp:
#
#   start_agent_process — A high-level helper that handles the full
#       request lifecycle: read JSON body → deserialize to Activity →
#       authenticate → route to adapter → return HTTP response.  Without
#       this, you'd write ~30 lines of boilerplate per endpoint.
#
#   jwt_authorization_middleware — An aiohttp middleware (a function that
#       wraps every request handler) that validates JWT bearer tokens.
#       In production, Azure Bot Service signs every request with a JWT
#       issued by login.microsoftonline.com.  This middleware verifies
#       the signature, audience, and issuer before letting the request
#       through.  If validation fails → 401 Unauthorized.
#
#   CloudAdapter — The Bot Framework protocol adapter.  It manages the
#       bidirectional communication between the bot and the channel
#       (Teams, Webchat, Emulator).  It handles Activity serialization,
#       turn context creation, and response sending.  The adapter is
#       created by AgentApplication and stored on agent_app.adapter.
from microsoft_agents.hosting.core import AgentApplication, AgentAuthConfiguration
from microsoft_agents.hosting.aiohttp import (
    start_agent_process,
    jwt_authorization_middleware,
    CloudAdapter,
)

# Note 4: aiohttp Web Framework Imports
# aiohttp is an async HTTP framework built on asyncio.  Key types:
#
#   Application  — The root container.  Holds routes, middleware, and a
#                  dict-like store for shared state (the "app dict").
#   Request      — Wraps an incoming HTTP request (headers, body, route params).
#   Response     — An outgoing HTTP response (status, headers, body).
#   FileResponse — Specialised Response that streams a file from disk with
#                  proper Content-Type and Content-Length headers.
#   run_app      — Convenience function that creates an asyncio event loop,
#                  binds to host:port, and serves requests until interrupted.
#                  This call BLOCKS — it runs forever until Ctrl+C or SIGTERM.
from aiohttp.web import (
    Request,
    Response,
    Application,
    run_app,
    FileResponse,
    middleware,
)


from aiohttp.helpers import content_disposition_header

from bot_storage import authorized_asset, valid_asset_signature
from config import DefaultConfig


def start_server(
    agent_application: AgentApplication,   # The fully-configured AgentApplication
                                           # instance created in app.py.  Contains
                                           # all registered message handlers.
    auth_configuration: AgentAuthConfiguration,  # Holds auth settings (e.g.
                                                 # anonymous_allowed=True for
                                                 # local dev without Azure AD).
):
    """Create and run the aiohttp server that hosts the bot endpoint.

    Parameters
    ----------
    agent_application : AgentApplication
        The SDK agent app with all message/event handlers registered.
    auth_configuration : AgentAuthConfiguration
        Authentication settings — tells the middleware whether to enforce
        Azure AD token validation or allow anonymous requests.

    Notes
    -----
    This function **blocks** (via ``run_app``) and only returns when the
    process is killed.
    """

    export_mime = {".csv": "text/csv; charset=utf-8", ".json": "application/json",
                   ".png": "image/png", ".svg": "image/svg+xml", ".pdf": "application/pdf",
                   ".html": "text/html; charset=utf-8"}  # exports are sent as attachments, never rendered here

    async def serve_asset(req: Request) -> Response:
        route = req.match_info["route"]
        name = req.match_info["filename"]
        mime = export_mime.get(Path(name).suffix.lower())
        if mime is None or (route == "plots" and mime != "image/png"):
            return Response(status=404)
        turn, expiry, signature = req.match_info["turn"], req.query.get("exp", ""), req.query.get("sig", "")
        safe_headers = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"}
        # Verdict on the signature first, so a bad link never reveals whether the file exists.
        if not valid_asset_signature(route, turn, name, expiry, signature):
            return Response(
                status=403, content_type="text/html", charset="utf-8", headers=safe_headers,
                text="<p>This download link has expired. Click <b>Refresh downloads</b> "
                     "on the figure card in Teams.</p>",
            )
        path = authorized_asset(route, turn, name, expiry, signature)
        if path is None:
            return Response(status=404)
        headers = {
            **safe_headers,
            "Content-Type": mime,
            "Cache-Control": "private, no-store",
            "Referrer-Policy": "no-referrer",
        }
        if route == "exports":
            headers["Content-Disposition"] = content_disposition_header(
                "attachment", filename=name
            )
        return FileResponse(path, headers=headers)

    async def entry_point(req: Request) -> Response:
        """Handle every POST to /api/messages.

        Note 7: The Bot Framework Request Lifecycle
        --------------------------------------------
        When a user sends a message in Teams or Webchat, this is what happens:

          1. User types "parse my file" in Teams.
          2. Teams sends the message to the Azure Bot Service.
          3. Bot Service wraps it in a Bot Framework **Activity** (JSON)
             and POSTs it to this endpoint with a JWT bearer token.
          4. jwt_authorization_middleware validates the JWT.
          5. This handler is called.
          6. start_agent_process() deserialises the Activity JSON.
          7. The CloudAdapter creates a **TurnContext** (a per-message
             context object with send/update/delete methods).
          8. The adapter invokes the matching handler in AgentApplication
             (e.g., on_message_activity in app.py).
          9. The handler calls process_message() (ai_agent.py) which runs
             the Azure OpenAI function-calling loop.
         10. The handler sends the response back via turn_context.send_activity().
         11. The adapter serialises the response and returns 200 OK.
         12. Bot Service relays the response to Teams.
         13. User sees the bot's reply.

        All of steps 6-11 are handled by start_agent_process().
        This handler just retrieves dependencies and calls it.
        """
        agent: AgentApplication = req.app["agent_app"]
        adapter: CloudAdapter = req.app["adapter"]
        return await start_agent_process(req, agent, adapter)

    # ── Build the aiohttp Application ────────────────────────────────
    # Note 8: Middleware Stack
    # aiohttp middleware is a list of functions that wrap every request
    # handler.  They execute in order, forming a pipeline:
    #
    #   HTTP Request → jwt_authorization_middleware → route handler → HTTP Response
    #
    # The JWT middleware checks the Authorization header BEFORE any route
    # handler runs.  If the token is invalid, it short-circuits with 401
    # and the route handler never executes.  This is the **Chain of
    # Responsibility** pattern — each middleware decides whether to pass
    # the request to the next handler or reject it.
    #
    # In local development with anonymous_allowed=True, the middleware
    # lets all requests through (no JWT required).  This is controlled
    # by the AgentAuthConfiguration injected into the app dict.
    # Paths that bypass JWT auth (health probes, static assets)
    _SKIP_AUTH_PATHS = {"/health", "/plots", "/exports"}

    @middleware
    async def selective_jwt_middleware(request, handler):
        """Apply JWT auth only to bot API routes, not health/static."""
        path = request.path
        if (
            path in _SKIP_AUTH_PATHS
            or path.startswith("/plots/")
            or path.startswith("/exports/")
        ):
            return await handler(request)
        return await jwt_authorization_middleware(request, handler)

    APP = Application(middlewares=[selective_jwt_middleware])

    APP.router.add_post("/api/messages", entry_point)
    APP.router.add_get("/api/messages", lambda _: Response(status=200))
    APP.router.add_get("/health", lambda _: Response(status=200, text="OK"))
    APP.router.add_get(r"/{route:plots|exports}/{turn}/{filename}", serve_asset)

    # ── Inject dependencies into the app dict ────────────────────────
    # Note 10: Service Locator Pattern
    # aiohttp's app dict (APP["key"]) acts as a lightweight **service
    # locator** — a registry where you store shared objects that any
    # request handler can retrieve.  This avoids global variables and
    # makes testing easier (you can inject mock objects into the dict).
    #
    # Alternative patterns:
    #   - **Dependency Injection**: Pass objects directly to handlers.
    #     aiohttp doesn't support constructor injection natively.
    #   - **Global singletons**: Simpler but harder to test/mock.
    #   - **Request-scoped objects**: Create per-request (e.g., DB sessions).
    #     Not needed here since the adapter and agent are long-lived.
    APP["agent_configuration"] = auth_configuration
    APP["agent_app"] = agent_application
    APP["adapter"] = agent_application.adapter

    # ── Start the server ─────────────────────────────────────────────
    # Note 11: Blocking Server Start
    # run_app() does several things under the hood:
    #   1. Creates (or reuses) an asyncio event loop.
    #   2. Binds a TCP socket to host:port.
    #   3. Starts the aiohttp request handler coroutine.
    #   4. Runs the event loop FOREVER (blocks the calling thread).
    #   5. On SIGTERM/SIGINT (Ctrl+C), gracefully shuts down:
    #      - Stops accepting new connections.
    #      - Waits for in-flight requests to complete.
    #      - Closes the socket.
    #
    # host="0.0.0.0" means listen on ALL network interfaces (not just
    # localhost).  This is required inside Docker/Azure App Service so
    # the container's port mapping works.  For local-only development,
    # you could use "127.0.0.1" to prevent external access.
    #
    # PORT=3978 is the Bot Framework Emulator convention.  Azure App Service
    # injects PORT=8000 (or 80) via environment variable.
    try:
        run_app(
            APP, host="127.0.0.1" if DefaultConfig.ALLOW_LOOPBACK_UPLOADS else "0.0.0.0",
            port=int(environ.get("PORT", 3978)),
            access_log_format='%a "%m %s" %b',
        )
    except Exception as error:
        raise error
