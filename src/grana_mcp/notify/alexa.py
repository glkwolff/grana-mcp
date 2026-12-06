"""The house's Alexa speaks a reminder out loud, through the Voice Monkey skill
(https://voicemonkey.io, API v3 ``/announce``).

The token lives in the keyring (``GRANA_VOICEMONKEY_TOKEN`` as fallback) and the
speaker id(s) in ``GRANA_ALEXA_DEVICE`` (comma separated). Only the spoken sentence
goes to Voice Monkey (a first name and an amount of water), never anything financial.
Logs carry only status codes.
"""

from __future__ import annotations

import logging
import os

import httpx
import keyring
import keyring.errors

from grana_mcp import config

log = logging.getLogger(__name__)

URL = "https://api-v3.voicemonkey.io/announce"
KEYRING_USER = "voicemonkey"
ENV_TOKEN = "GRANA_VOICEMONKEY_TOKEN"  # noqa: S105 (env var name)
ENV_DEVICE = "GRANA_ALEXA_DEVICE"
MAX_SPEECH = 300


def token() -> str | None:
    try:
        tok = keyring.get_password(config.KEYRING_SERVICE, KEYRING_USER)
    except keyring.errors.KeyringError:
        tok = None
    return tok or os.environ.get(ENV_TOKEN) or None


def devices() -> list[str]:
    raw = os.environ.get(ENV_DEVICE, "")
    return [d.strip() for d in raw.split(",") if d.strip()][:10]


def ready() -> bool:
    return bool(token() and devices())


def announce(client: httpx.Client, speech: str) -> bool:
    """Speak ``speech`` on the configured speakers; False if not configured or it failed."""
    tok, devs = token(), devices()
    if not tok or not devs or not speech:
        return False
    try:
        res = client.post(
            URL,
            json={"device": devs, "speech": speech[:MAX_SPEECH], "language": "pt-BR"},
            headers={"Authorization": f"Bearer {tok}"},
            timeout=20,
        )
    except httpx.HTTPError as exc:
        log.warning("alexa announce failed: %s", type(exc).__name__)
        return False
    if res.status_code != 200:
        log.warning("alexa announce answered %s", res.status_code)
        return False
    return True
