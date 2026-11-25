# agent_server.py
"""
Agent-Framework HTTP Server Entrypoint
======================================

Wraps the existing Prism Parser AI agent (ai_agent.py + app.py tool functions)
as an agent-framework-compatible agent served via ``azure.ai.agentserver``.

This entrypoint enables:
  - Local interactive debugging via ``agentdev run agent_server.py``
  - AI Toolkit Agent Inspector integration for visualising tool calls
  - VS Code F5 debugging with breakpoints in tool functions

The Bot Framework entrypoint (app.py / start_server.py) remains unchanged
for production Azure deployment.

Architectural Context
---------------------
This project has TWO server entrypoints for different purposes:

  1. **app.py → start_server.py** (Production)
     Bot Framework protocol → aiohttp → Microsoft 365 Agents SDK
     Used for: Teams deployment, Azure App Service, Bot Emulator

  2. **agent_server.py** (Development / Debugging) ← THIS FILE
     Agent Framework protocol → azure.ai.agentserver
     Used for: AI Toolkit Inspector, local testing, VS Code debugging

Both entrypoints share the SAME AI logic (ai_agent.process_message) and
the SAME tool implementations (app.TOOL_REGISTRY).  This file is just a
thin adapter that translates between the agent-framework message format
and our existing process_message() interface.

How to Run
----------
  Local:   ``agentdev run agent_server.py``
  VS Code: F5 with the "Agent Server" launch configuration
  Direct:  ``python agent_server.py``
"""

import logging

# Note 1: load_dotenv reads the .env file in the project root and injects
# its key=value pairs into os.environ.  override=True means .env values
# take precedence over existing env vars — useful during development when
# you want .env to always win.  In production (Azure App Service), env
# vars are set via Application Settings and there's no .env file.
from dotenv import load_dotenv

load_dotenv(override=True)

# Note 2: Agent Framework Imports — the agent-framework SDK provides a
# standard interface for building AI agents that can be tested locally
# with the AI Toolkit Agent Inspector.  Key types:
#
#   AgentResponse       — The complete response for non-streaming mode.
#                         Contains a list of Message objects.
#   AgentResponseUpdate — A single chunk in streaming mode.  Yielded from
#                         an async generator.  The Inspector displays these
#                         as they arrive, giving a "typing" effect.
#   AgentSession        — Represents a conversation session.  The framework
#                         manages session lifecycle (create/get/delete).
#   Content             — A content block within a message.  Type can be
#                         "text", "image", "file", etc.
#   Message             — A single message with role, contents, and metadata.
#
# from_agent_framework() is an adapter that takes any object implementing
# the run/create_session/get_session methods (duck typing) and wraps it
# in a proper HTTP server with the agent-framework protocol.
from agent_framework import AgentResponse, AgentResponseUpdate, AgentSession, Content, Message
from azure.ai.agentserver.agentframework import from_agent_framework

# Note 3: These imports pull in the SAME code used by the production bot.
# process_message is the Azure OpenAI function-calling loop (ai_agent.py),
# and TOOL_REGISTRY is the dict mapping tool names to handler functions
# (app.py).  By reusing them here, we guarantee that debugging in the
# Agent Inspector exercises the exact same code path as production.
from ai_agent import process_message
from app import TOOL_REGISTRY

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class PrismParserAgent:
    """Agent-framework-compatible wrapper (duck-typed SupportsAgentRun).

    Delegates to the existing ai_agent.process_message() function which
    handles Azure OpenAI function-calling with all 20 tool functions.

    Duck Typing Pattern
    -------------------
    The agent-framework SDK doesn't require inheriting from a base class.
    Instead, it uses **duck typing** (also called "structural subtyping"):
    any object that has ``run()``, ``create_session()``, and ``get_session()``
    methods with the right signatures is accepted.  This is a core Python
    pattern — "if it walks like a duck and quacks like a duck, it's a duck."

    The advantage is loose coupling: this class has zero dependency on the
    agent-framework SDK's class hierarchy.  If the SDK changes its base
    class, our code still works as long as the method signatures match.

    Adapter Pattern
    ---------------
    This class implements the **Adapter** design pattern: it adapts the
    agent-framework's Message-based interface to our process_message()
    function's simpler (user_text, chat_history, tool_registry) interface.
    The mapping is:

      Agent Framework Messages  →  Adapter  →  process_message()
      [
        Message(role="user", contents=[Content("text", text="parse file.prism")]),
        Message(role="assistant", contents=[Content("text", text="Found 3 tables...")])
      ]
      → user_text = "parse file.prism"
      → chat_history = [{"role": "assistant", "content": "Found 3 tables..."}]
    """

    def __init__(self):
        # Note 4: These metadata fields are displayed in the AI Toolkit
        # Agent Inspector UI.  The 'id' is used for routing/logging,
        # 'name' appears in the Inspector's agent list, and 'description'
        # is shown as a tooltip or subtitle.
        self.id = "prism-parser-agent"
        self.name = "Prism Parser Agent"
        self.description = "Analyses GraphPad Prism files using AI-powered tool calling"

    async def run(self, messages=None, *, stream=False, session=None, **kwargs):
        """Process messages through the existing AI agent pipeline.

        Parameters
        ----------
        messages : list[Message], optional
            The conversation history from the agent-framework client.
            Each Message has a ``role`` ("user" or "assistant") and
            ``contents`` (list of Content objects with text, images, etc.).
        stream : bool
            If True, return an async generator that yields response chunks
            (AgentResponseUpdate) for real-time display in the Inspector.
            If False, return a complete AgentResponse with all messages.
        session : AgentSession, optional
            The session context (conversation ID, metadata).  Not used here
            because our process_message() manages its own chat history.
        **kwargs
            Future-proofing for additional agent-framework parameters.

        Returns
        -------
        AgentResponse or AsyncGenerator[AgentResponseUpdate]
            Complete response (non-streaming) or chunked updates (streaming).

        Note 5: Streaming vs Non-Streaming
        -----------------------------------
        The agent-framework supports two response modes:

        - **Non-streaming** (stream=False): The entire response is computed
          before anything is sent back.  Simpler but the user sees nothing
          until the full response is ready.  Used by default.

        - **Streaming** (stream=True): Responses are sent as chunks via an
          async generator (yield).  The Inspector/client displays text as
          it arrives, giving faster perceived responsiveness.  However,
          since our process_message() is synchronous and returns a complete
          string, we can only yield the full response as a single chunk.
          True token-by-token streaming would require switching to the
          OpenAI streaming API (stream=True in chat.completions.create).
        """
        messages = messages or []

        # Note 6: Message Format Translation
        # The agent-framework uses a rich Message/Content model, but our
        # process_message() expects simple dicts: {"role": str, "content": str}.
        # This loop extracts text from the framework's nested structure.
        #
        # The framework's Message objects may contain:
        #   - msg.contents = [Content("text", text="..."), Content("image", ...)]
        #   - msg.text = "..."  (shorthand for single-text messages)
        #   - str(msg)  (fallback for unknown message types)
        #
        # We only keep the LAST user message as user_text (the current turn)
        # and collect all non-user messages into chat_history for context.
        user_text = ""
        chat_history: list[dict] = []

        for msg in messages:
            role = getattr(msg, "role", "user")
            # Extract text content from the Message's contents list.
            # Multiple Content objects are concatenated (e.g., if the user
            # sends text + an image description, we combine them).
            if hasattr(msg, "contents") and msg.contents:
                text = ""
                for c in msg.contents:
                    if hasattr(c, "text") and c.text:
                        text += c.text
                content = text
            elif hasattr(msg, "text"):
                content = msg.text
            else:
                content = str(msg)

            if role == "user":
                user_text = content
            else:
                chat_history.append({"role": role, "content": content})

        if not user_text:
            user_text = "Hello"

        # Note 7: Core Delegation — this is the adapter's main job.
        # We call the EXACT same process_message() that the production
        # bot uses.  The underscore _ discards the updated chat_history
        # because the agent-framework manages conversation state externally
        # (it sends the full history on each request rather than relying
        # on server-side state).  This is the "stateless server" pattern.
        try:
            ai_response, _ = process_message(
                user_text=user_text,
                chat_history=chat_history,
                tool_registry=TOOL_REGISTRY,
            )
        except Exception as exc:
            logger.exception("Error in process_message")
            ai_response = f"Error processing your request: {exc}"

        # Note 8: Response Construction — we wrap the plain text response
        # from process_message() in the agent-framework's structured types.
        #
        # Streaming mode returns an async generator function.  The generator
        # yields a SINGLE AgentResponseUpdate containing the full response.
        # For true incremental streaming, you'd need to modify process_message()
        # to yield partial results as they're generated.
        #
        # Non-streaming mode returns an AgentResponse with a list of Messages.
        # The response_id is a fixed string here; in a production system you'd
        # use a UUID for traceability.
        if stream:
            async def _stream():
                yield AgentResponseUpdate(
                    contents=[Content("text", text=ai_response)],
                    role="assistant",
                    author_name=self.name,
                )
            return _stream()
        else:
            return AgentResponse(
                messages=[Message(role="assistant", contents=[Content("text", text=ai_response)])],
                response_id="prism-response",
            )

    def create_session(self, **kwargs):
        """Create a new conversation session.

        Note 9: Session Management
        --------------------------
        The agent-framework manages session lifecycle externally.  These
        methods are required by the duck-typed protocol but our agent is
        stateless (process_message receives full history each call), so
        we just delegate to AgentSession without additional logic.

        In a stateful agent, you'd store conversation history, user
        preferences, or parsed file caches in the session object.
        """
        return AgentSession(**kwargs)

    def get_session(self, *, service_session_id, **kwargs):
        """Retrieve an existing session by its service-assigned ID."""
        return AgentSession(service_session_id=service_session_id, **kwargs)


# Note 10: Module-level agent instance — created once when the module is
# imported.  from_agent_framework(agent) wraps it in an HTTP server that
# speaks the agent-framework protocol.  The if __name__ == "__main__"
# guard ensures the server only starts when this file is run directly
# (not when imported by tests or other modules).
agent = PrismParserAgent()

if __name__ == "__main__":
    from_agent_framework(agent).run()
