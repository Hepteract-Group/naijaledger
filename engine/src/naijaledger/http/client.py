import logging
import ssl
from urllib.parse import urlparse

import httpx
import truststore

from naijaledger.config import Settings, load_settings

logger = logging.getLogger("naijaledger.http")


def hostname_allows_insecure_tls(hostname: str | None, settings: Settings) -> bool:
    """True when founder allowlisted this host for expired/broken TLS (NOCOPO)."""
    if not hostname:
        return False
    host = hostname.lower().rstrip(".")
    allowed = {item.lower().rstrip(".") for item in settings.http_insecure_tls_hosts}
    if host in allowed:
        return True
    return any(host.endswith(f".{item}") for item in allowed)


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

    Pass ``url`` / ``hostname`` (or ``insecure=True``) to disable TLS verify for
    hosts in ``Settings.http_insecure_tls_hosts`` (founder-directed NOCOPO).
    """
    config = settings or load_settings()
    host = hostname
    if host is None and url is not None:
        host = urlparse(url).hostname
    use_insecure = insecure if insecure is not None else hostname_allows_insecure_tls(host, config)
    if use_insecure:
        logger.warning(
            "TLS certificate verification disabled for host=%s (HTTP_INSECURE_TLS_HOSTS)",
            host or "(explicit)",
        )
        verify: bool | ssl.SSLContext = False
    else:
        verify = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return httpx.Client(
        timeout=timeout if timeout is not None else config.fetch_http_timeout,
        verify=verify,
    )
