"""SSRF + host allowlist for enhancer ingest (spec 0051)."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

_BLOCKED_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})
# RFC 6598 shared address space. Python 3.14 does not mark this as is_private.
_CGNAT_V4 = ipaddress.ip_network("100.64.0.0/10")


def _address_blocked(addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    mapped = addr.ipv4_mapped if isinstance(addr, ipaddress.IPv6Address) else None
    if mapped is not None:
        return _address_blocked(mapped)
    if isinstance(addr, ipaddress.IPv4Address) and addr in _CGNAT_V4:
        return True
    return bool(
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_multicast
        or addr.is_unspecified
    )


def _hostname_blocked(hostname: str) -> bool:
    normalized = hostname.lower().rstrip(".")
    if normalized in _BLOCKED_HOSTS or normalized.endswith(".localhost"):
        return True
    try:
        addr = ipaddress.ip_address(normalized)
    except ValueError:
        return False
    return _address_blocked(addr)


def _resolve_host_addresses(hostname: str) -> list[str]:
    """Return resolved IP strings for hostname (patch point for tests)."""
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        msg = f"enhancer ingest could not resolve host: {hostname}"
        raise ValueError(msg) from exc
    addresses: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        host = sockaddr[0]
        if isinstance(host, str):
            addresses.append(host)
    return addresses


def _resolved_addresses_blocked(hostname: str) -> bool:
    """Reject names that resolve to private/loopback/link-local ranges."""
    for raw in _resolve_host_addresses(hostname):
        try:
            addr = ipaddress.ip_address(raw)
        except ValueError:
            continue
        if _address_blocked(addr):
            return True
    return False


def assert_enhancer_url_allowed(url: str, *, allowed_hosts: frozenset[str]) -> None:
    """Reject non-http(s), blocked hosts, off-allowlist hosts, and banned DNS answers."""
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
    # IP literals already covered by _hostname_blocked; resolve hostnames.
    try:
        ipaddress.ip_address(normalized)
    except ValueError:
        if _resolved_addresses_blocked(hostname):
            msg = f"host resolves to blocked address for enhancer ingest: {hostname}"
            raise ValueError(msg) from None


def normalize_allowed_hosts(hosts: set[str] | frozenset[str] | list[str]) -> frozenset[str]:
    return frozenset(host.lower().rstrip(".") for host in hosts)
