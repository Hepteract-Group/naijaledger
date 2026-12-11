import ssl

import httpx
import pytest

from naijaledger.config import Settings
from naijaledger.http.client import (
    create_http_client,
    hostname_allows_insecure_tls,
    url_allows_insecure_tls,
)


def test_create_http_client_returns_configured_client() -> None:
    client = create_http_client()
    try:
        assert isinstance(client, httpx.Client)
    finally:
        client.close()


def test_nocopo_host_is_on_insecure_tls_allowlist() -> None:
    settings = Settings()
    assert hostname_allows_insecure_tls("nocopo.bpp.gov.ng", settings)
    assert url_allows_insecure_tls("https://nocopo.bpp.gov.ng/Open-Data", settings)
    assert not hostname_allows_insecure_tls("data.open-contracting.org", settings)
    # Exact host only — no subdomain / suffix match.
    assert not hostname_allows_insecure_tls("www.nocopo.bpp.gov.ng", settings)
    assert not hostname_allows_insecure_tls("evil.nocopo.bpp.gov.ng", settings)
    assert not hostname_allows_insecure_tls("notnocopo.bpp.gov.ng", settings)
    assert not hostname_allows_insecure_tls("bpp.gov.ng", settings)


def test_create_http_client_insecure_for_allowlisted_url() -> None:
    client = create_http_client(url="https://nocopo.bpp.gov.ng/Open-Data")
    try:
        pool = client._transport._pool  # noqa: SLF001 — httpx has no public verify getter
        ctx = pool._ssl_context  # noqa: SLF001
        assert ctx is not None
        assert ctx.verify_mode == ssl.CERT_NONE
        assert ctx.check_hostname is False
    finally:
        client.close()


def test_create_http_client_rejects_insecure_without_allowlist() -> None:
    with pytest.raises(ValueError, match="HTTP_INSECURE_TLS_HOSTS"):
        create_http_client(hostname="example.com", insecure=True)
