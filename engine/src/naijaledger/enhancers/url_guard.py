"""SSRF + host allowlist for enhancer ingest (spec 0051)."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

_BLOCKED_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})


def _hostname_blocked(hostname: str) -> bool:
    normalized = hostname.lower().rstrip(".")
    if normalized in _BLOCKED_HOSTS or normalized.endswith(".localhost"):
        return True
    try:
        addr = ipaddress.ip_address(normalized)
    except ValueError:
        return False
    return bool(
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_multicast
    )


def assert_enhancer_url_allowed(url: str, *, allowed_hosts: frozenset[str]) -> None:
    """Reject non-http(s), blocked hosts, and hosts outside the source allowlist."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        msg = f"unsupported URL scheme for enhancer ingest: {parsed.scheme!r}"
        raise ValueError(msg)
    if parsed.username or parsed.password:
        msg = "enhancer ingest rejects URLs with userinfo"
        raise ValueError(msg)
    hostname = parsed.hostname
    if not hostname:
        msg = "URL hostname is required for enhancer ingest"
        raise ValueError(msg)
    if _hostname_blocked(hostname):
        msg = f"blocked hostname for enhancer ingest: {hostname}"
        raise ValueError(msg)
    normalized = hostname.lower().rstrip(".")
    allow = {host.lower().rstrip(".") for host in allowed_hosts}
    if normalized not in allow:
        msg = f"host not on enhancer allowlist: {hostname}"
        raise ValueError(msg)


def normalize_allowed_hosts(hosts: set[str] | frozenset[str] | list[str]) -> frozenset[str]:
    return frozenset(host.lower().rstrip(".") for host in hosts)
