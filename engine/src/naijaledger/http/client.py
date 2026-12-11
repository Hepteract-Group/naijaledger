import logging
import ssl
from urllib.parse import urlparse

import httpx
import truststore

from naijaledger.config import Settings, load_settings

logger = logging.getLogger("naijaledger.http")


def hostname_allows_insecure_tls(hostname: str | None, settings: Settings) -> bool:
    """True only for an exact allowlisted host (no subdomain / suffix match)."""
    if not hostname:
        return False
    host = hostname.lower().rstrip(".")
    allowed = {item.lower().rstrip(".") for item in settings.http_insecure_tls_hosts}
    return host in allowed


def url_allows_insecure_tls(url: str, settings: Settings) -> bool:
    return hostname_allows_insecure_tls(urlparse(url).hostname, settings)


def create_http_client(
    settings: Settings | None = None,
    *,
    timeout: float | None = None,
    url: str | None = None,
    hostname: str | None = None,
    insecure: bool | None = None,
) -> httpx.Client:
    """Build an httpx client.

    Pass ``url`` / ``hostname`` to disable TLS verify only when that exact host
    is in ``Settings.http_insecure_tls_hosts`` (founder-directed NOCOPO).
    ``insecure=True`` still requires the host to be on the allowlist.
    """
    config = settings or load_settings()
    host = hostname
    if host is None and url is not None:
        host = urlparse(url).hostname
    allowlisted = hostname_allows_insecure_tls(host, config)
    if insecure is True and not allowlisted:
        msg = f"insecure=True requires an exact HTTP_INSECURE_TLS_HOSTS match; got host={host!r}"
        raise ValueError(msg)
    use_insecure = allowlisted and (insecure is True or insecure is None)
    if use_insecure:
        logger.warning(
            "TLS certificate verification disabled for host=%s (HTTP_INSECURE_TLS_HOSTS)",
            host,
        )
        verify: bool | ssl.SSLContext = False
    else:
        verify = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return httpx.Client(
        timeout=timeout if timeout is not None else config.fetch_http_timeout,
        verify=verify,
    )
