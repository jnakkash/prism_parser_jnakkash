"""Bearer token for downloading a user's Teams file upload.

Never log the token, the URL or its query string; failures log the exception type only.
"""
import asyncio
import logging
import sys
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

CONNECTION_MANAGER = None  # set by app.py (an MsalConnectionManager)
_TIMEOUT_SECONDS = 10


async def file_token(url: str, tenant_id: str | None) -> str | None:
    """Token for https://<host>/.default, or None (local run, non-https, no connection, any failure).

    tenant_id is accepted but unused: MsalAuth.get_access_token has no tenant parameter.
    """
    try:
        target = urlsplit(url)
        if "--local" in sys.argv or target.scheme != "https" or not target.hostname or CONNECTION_MANAGER is None:
            return None
        resource = f"https://{target.hostname}"
        connection = CONNECTION_MANAGER.get_default_connection()
        token = await asyncio.wait_for(
            connection.get_access_token(resource, [resource + "/.default"]), _TIMEOUT_SECONDS)
        return token or None
    except Exception as exc:  # token trouble must never block the tempauth path
        logger.warning("File download token unavailable (%s).", type(exc).__name__)
        return None


def warn_if_client_secret(manager) -> None:
    try:
        auth_type = manager.get_default_connection_configuration().AUTH_TYPE
    except Exception:
        return
    if getattr(auth_type, "value", auth_type) == "ClientSecret":
        logger.warning("File downloads need a certificate, FIC or managed identity by 2027-03-01.")
