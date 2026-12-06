"""OAuth client registration.

Two ways to become a client:

* **Client ID Metadata Documents** (primary): the ``client_id`` is an HTTPS URL serving the
  client's metadata as JSON. We fetch it (SSRF-guarded, size/time limited) and cache it.
* **Dynamic Client Registration** (RFC 7591, fallback): ``POST /oauth/register``.
"""

import asyncio
import ipaddress
import json
import secrets
import socket
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.oauth.models import OAuthClient
from app.oauth.service import OAuthError, acceptable_redirect_uri, hash_token, now

METADATA_TTL = timedelta(hours=24)
METADATA_STALE_OK = timedelta(days=7)  # serve a stale copy if a refresh fails
MAX_METADATA_BYTES = 64 * 1024
FETCH_TIMEOUT = 5.0
AUTH_METHODS = {"none", "client_secret_post", "client_secret_basic"}


class RegistrationError(Exception):
    def __init__(self, error: str, description: str):
        super().__init__(description)
        self.error, self.description = error, description

    def body(self) -> dict:
        return {"error": self.error, "error_description": self.description}


def is_metadata_url(client_id: str) -> bool:
    parts = urlsplit(client_id)
    return parts.scheme == "https" and bool(parts.hostname) and parts.path not in ("", "/")


# ------------------------------------------------------------------ validation


def _text(meta: dict, key: str, limit: int) -> str:
    value = meta.get(key) or ""
    if not isinstance(value, str) or len(value) > limit:
        raise RegistrationError(
            "invalid_client_metadata", f"{key} must be a string ≤ {limit} chars"
        )
    return value.strip()


def _https_or_empty(meta: dict, key: str) -> str:
    value = _text(meta, key, 500)
    if value and urlsplit(value).scheme != "https":
        raise RegistrationError("invalid_client_metadata", f"{key} must be an https URL")
    return value


SUPPORTED_GRANT_TYPES = ("authorization_code", "refresh_token")


def validate_metadata(meta: dict) -> dict:
    """Normalize client metadata shared by DCR and metadata documents."""
    if not isinstance(meta, dict):
        raise RegistrationError("invalid_client_metadata", "Metadata must be a JSON object")
    uris = meta.get("redirect_uris")
    if not isinstance(uris, list) or not uris or len(uris) > 20:
        raise RegistrationError("invalid_redirect_uri", "redirect_uris must be a non-empty list")
    for uri in uris:
        if not isinstance(uri, str) or len(uri) > 1000 or not acceptable_redirect_uri(uri):
            raise RegistrationError(
                "invalid_redirect_uri", f"Redirect URI must be https or loopback: {uri!r}"
            )
    method = meta.get("token_endpoint_auth_method") or "none"
    if method not in AUTH_METHODS:
        raise RegistrationError(
            "invalid_client_metadata", f"Unsupported token_endpoint_auth_method: {method}"
        )
    requested = meta.get("grant_types") or ["authorization_code"]
    if not isinstance(requested, list) or "authorization_code" not in requested:
        raise RegistrationError(
            "invalid_client_metadata", "grant_types must include authorization_code"
        )
    # Grant types we don't offer (e.g. Claude lists jwt-bearer) are ignored rather than
    # rejected: RFC 7591 lets the server narrow them, and a metadata document can't negotiate.
    grant_types = [g for g in SUPPORTED_GRANT_TYPES if g in requested]
    response_types = meta.get("response_types") or ["code"]
    if response_types != ["code"]:
        raise RegistrationError("invalid_client_metadata", "Only response_types=['code']")
    return {
        "client_name": _text(meta, "client_name", 200),
        "client_uri": _https_or_empty(meta, "client_uri"),
        "logo_uri": _https_or_empty(meta, "logo_uri"),
        "redirect_uris": list(dict.fromkeys(uris)),
        "token_endpoint_auth_method": method,
        "grant_types": grant_types,
    }


# ------------------------------------------------------------------ Dynamic Client Registration


async def register(session: AsyncSession, meta: dict) -> dict:
    clean = validate_metadata(meta)
    method = clean["token_endpoint_auth_method"]
    secret = secrets.token_urlsafe(32) if method != "none" else None
    client = OAuthClient(
        client_id=f"dcr_{secrets.token_urlsafe(18)}",
        client_name=clean["client_name"],
        client_uri=clean["client_uri"],
        logo_uri=clean["logo_uri"],
        redirect_uris=clean["redirect_uris"],
        source="dcr",
        token_endpoint_auth_method=method,
        client_secret_hash=hash_token(secret) if secret else None,
    )
    session.add(client)
    await session.flush()
    out = {
        "client_id": client.client_id,
        "client_id_issued_at": int(client.created_at.timestamp()),
        **clean,
        "response_types": ["code"],
    }
    if secret:
        out["client_secret"] = secret
        out["client_secret_expires_at"] = 0
    return out


# ------------------------------------------------------------------ metadata documents


def _public_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


async def _check_host(host: str, port: int) -> None:
    """Refuse hosts that resolve to private, loopback, link-local or other non-public addresses."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise OAuthError("invalid_client", f"Cannot resolve {host}") from exc
    if not infos or not all(_public_ip(info[4][0]) for info in infos):
        raise OAuthError("invalid_client", "Client metadata host is not publicly routable")


async def fetch_document(url: str) -> dict:
    """GET the metadata document: https only, no redirects, public IPs, size + time limits."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.username or parts.password:
        raise OAuthError("invalid_client", "client_id must be an https URL")
    await _check_host(parts.hostname, parts.port or 443)
    try:
        async with (
            httpx.AsyncClient(timeout=FETCH_TIMEOUT, follow_redirects=False) as client,
            client.stream("GET", url, headers={"Accept": "application/json"}) as r,
        ):
            if r.status_code != 200:
                raise OAuthError("invalid_client", f"Client metadata returned {r.status_code}")
            body = b""
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) > MAX_METADATA_BYTES:
                    raise OAuthError("invalid_client", "Client metadata document too large")
    except httpx.HTTPError as exc:
        raise OAuthError("invalid_client", "Could not fetch client metadata") from exc
    try:
        return json.loads(body)
    except ValueError as exc:
        raise OAuthError("invalid_client", "Client metadata is not valid JSON") from exc


# Indirection so tests can stub network access.
fetcher = fetch_document


async def metadata_client(session: AsyncSession, client_id: str) -> OAuthClient:
    row = await session.scalar(select(OAuthClient).where(OAuthClient.client_id == client_id))
    t = now()
    if row is not None and row.fetched_at and t - row.fetched_at < METADATA_TTL:
        return row
    try:
        doc = await fetcher(client_id)
        if not isinstance(doc, dict) or doc.get("client_id") != client_id:
            raise OAuthError("invalid_client", "Metadata client_id does not match its URL")
        try:
            clean = validate_metadata(doc)
        except RegistrationError as exc:
            raise OAuthError("invalid_client", exc.description) from exc
        if clean["token_endpoint_auth_method"] != "none":
            raise OAuthError("invalid_client", "Metadata-document clients must be public")
    except OAuthError:
        if row is not None and row.fetched_at and t - row.fetched_at < METADATA_STALE_OK:
            return row
        raise
    if row is None:
        row = OAuthClient(client_id=client_id, source="metadata")
        session.add(row)
    row.client_name = clean["client_name"]
    row.client_uri = clean["client_uri"]
    row.logo_uri = clean["logo_uri"]
    row.redirect_uris = clean["redirect_uris"]
    row.token_endpoint_auth_method = "none"
    row.fetched_at = t
    await session.flush()
    return row
