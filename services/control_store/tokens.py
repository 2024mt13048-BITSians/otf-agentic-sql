"""Confirm-token hashing and lifecycle helpers.

Raw token is shown once to the client; only HMAC-SHA256(hash) is stored.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


class TokenConflictError(Exception):
    """Token already consumed or invalid — map to HTTP 409."""


class TokenNotFoundError(Exception):
    """Unknown or expired token — map to HTTP 404/400."""


class TokenBindingError(Exception):
    """Token exists but belongs to another session / tenant / purpose — map to HTTP 403.

    The token is left unconsumed so its own session can still use it.
    """


PURPOSES = frozenset({"write", "restore"})


def _secret() -> bytes:
    return os.environ.get("CONFIRM_HMAC_SECRET", "dev_confirm_hmac_change_me").encode()


def hash_token(raw: str) -> str:
    return hmac.new(_secret(), raw.encode(), hashlib.sha256).hexdigest()


def hash_preview(canonical: str) -> str:
    return hashlib.sha256(canonical.encode()).hexdigest()


def new_raw_token() -> str:
    return secrets.token_urlsafe(32)


@dataclass
class IssuedToken:
    raw: str
    token_hash: str
    preview_hash: str
    expires_at: datetime


def issue(
    preview_canonical: str | None = None,
    *,
    preview_hash: str | None = None,
    ttl_sec: int | None = None,
) -> IssuedToken:
    """Mint a raw token. Pass the computed `preview_hash`, or a canonical string to hash."""
    if preview_hash is None:
        if preview_canonical is None:
            raise ValueError("preview_hash or preview_canonical required")
        preview_hash = hash_preview(preview_canonical)
    ttl = ttl_sec if ttl_sec is not None else int(os.environ.get("CONFIRM_TTL_SEC", "600"))
    raw = new_raw_token()
    return IssuedToken(
        raw=raw,
        token_hash=hash_token(raw),
        preview_hash=preview_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=ttl),
    )
