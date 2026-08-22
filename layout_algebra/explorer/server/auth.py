"""Simple HTTP Basic Auth for the layout explorer.

Enable by setting credentials via environment:

  EXPLORER_AUTH_USER=explorer          # default: explorer
  EXPLORER_AUTH_PASSWORD=secret        # required to enable auth
  EXPLORER_AUTH_REALM=Layout Explorer  # optional WWW-Authenticate realm
  EXPLORER_AUTH_DISABLED=1             # force open (LAN debug only)

Or a single combined form:

  EXPLORER_BASIC_AUTH=user:password
"""

from __future__ import annotations

import base64
import os
import secrets
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


# Paths reachable without credentials (liveness only).
_PUBLIC_PATHS = frozenset({"/api/health"})


def _parse_credentials() -> tuple[str, str] | None:
    if os.environ.get("EXPLORER_AUTH_DISABLED", "").strip() in {"1", "true", "yes"}:
        return None
    combined = os.environ.get("EXPLORER_BASIC_AUTH", "").strip()
    if combined and ":" in combined:
        user, _, password = combined.partition(":")
        if user and password:
            return user, password
    user = os.environ.get("EXPLORER_AUTH_USER", "explorer").strip() or "explorer"
    password = os.environ.get("EXPLORER_AUTH_PASSWORD", "").strip()
    if not password:
        return None
    return user, password


def auth_enabled() -> bool:
    return _parse_credentials() is not None


def auth_user() -> str | None:
    creds = _parse_credentials()
    return creds[0] if creds else None


class BasicAuthMiddleware(BaseHTTPMiddleware):
    """Challenge all routes except /api/health when a password is configured."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        creds = _parse_credentials()
        if creds is None:
            return await call_next(request)

        path = request.url.path
        if path in _PUBLIC_PATHS:
            return await call_next(request)

        expected_user, expected_password = creds
        header = request.headers.get("Authorization", "")
        if header.startswith("Basic "):
            try:
                raw = base64.b64decode(header[6:].strip()).decode("utf-8")
                user, _, password = raw.partition(":")
            except Exception:
                user, password = "", ""
            user_ok = secrets.compare_digest(user, expected_user)
            pass_ok = secrets.compare_digest(password, expected_password)
            if user_ok and pass_ok:
                return await call_next(request)

        realm = os.environ.get("EXPLORER_AUTH_REALM", "Layout Explorer")
        return Response(
            content="Unauthorized",
            status_code=401,
            headers={"WWW-Authenticate": f'Basic realm="{realm}", charset="UTF-8"'},
            media_type="text/plain",
        )


def auth_status_payload() -> dict:
    """Small diagnostic blob for /api/health."""
    creds = _parse_credentials()
    return {
        "auth_required": creds is not None,
        "auth_user": creds[0] if creds else None,
    }
