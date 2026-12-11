import httpx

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


def test_create_http_client_insecure_for_allowlisted_url() -> None:
    import ssl

    client = create_http_client(url="https://nocopo.bpp.gov.ng/Open-Data")
    try:
        pool = client._transport._pool  # noqa: SLF001 — httpx has no public verify getter
        ctx = pool._ssl_context  # noqa: SLF001
        assert ctx is not None
        assert ctx.verify_mode == ssl.CERT_NONE
        assert ctx.check_hostname is False
    finally:
        client.close()
