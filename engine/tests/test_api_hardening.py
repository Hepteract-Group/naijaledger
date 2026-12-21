"""OpenAPI / versioning / rate-limit tests (spec 0024 / E9.2)."""

from collections.abc import Generator

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.engine import Connection

from naijaledger.api.app import create_app
from naijaledger.api.deps import get_connection
from naijaledger.api.rate_limit import client_key, create_fixed_window_limiter
from naijaledger.api.v1.graph import get_memgraph_client
from naijaledger.config import Settings
from naijaledger.graph.client import MemgraphClient


def _override_memgraph_unavailable(application: FastAPI) -> None:
    """In-process API tests must not open live bolt://localhost:7687 (spec 0068)."""

    def _none() -> Generator[MemgraphClient | None, None, None]:
        yield None

    application.dependency_overrides[get_memgraph_client] = _none


def _settings(**overrides: object) -> Settings:
    base = Settings(
        api_rate_limit_enabled=True,
        api_rate_limit_per_minute=5,
        api_trust_forwarded_for=False,
        api_cors_origins=["http://localhost:5174"],
    )
    return base.model_copy(update=overrides)


def test_openapi_describes_flags_as_hypotheses() -> None:
    client = TestClient(create_app(_settings(api_rate_limit_enabled=False)))
    spec = client.get("/openapi.json").json()
    description = spec["info"]["description"].lower()
    assert "hypothes" in description
    assert "not verified" in description or "verified claims" in description
    tag_names = {tag["name"] for tag in spec["tags"]}
    assert {"sources", "parties", "flags"} <= tag_names


def test_api_version_header_on_v1(
    db_connection: Connection,
) -> None:
    application = create_app(_settings(api_rate_limit_enabled=False))

    def _override() -> Generator[Connection, None, None]:
        yield db_connection

    application.dependency_overrides[get_connection] = _override
    client = TestClient(application)
    response = client.get("/v1/parties")
    assert response.status_code == 200
    assert response.headers.get("api-version") == "1"


def test_rate_limit_returns_429_with_retry_after(
    db_connection: Connection,
) -> None:
    application = create_app(_settings(api_rate_limit_per_minute=5))

    def _override() -> Generator[Connection, None, None]:
        yield db_connection

    application.dependency_overrides[get_connection] = _override
    client = TestClient(application)
    origin = {"Origin": "http://localhost:5174"}
    for _ in range(5):
        assert client.get("/v1/parties", headers=origin).status_code == 200
    limited = client.get("/v1/parties", headers=origin)
    assert limited.status_code == 429
    assert limited.headers.get("retry-after") is not None
    assert limited.headers.get("api-version") == "1"
    assert limited.headers.get("access-control-allow-origin") == "http://localhost:5174"
    assert client.get("/health").status_code == 200


# One primary-nav click-through (Explore→Map→Graph→Stories→Sources). Facets appear on
# Explore, Map, and Sources. Paths match web/src page fetches; query strings optional
# for limiter accounting (non-429 statuses are ignored on purpose).
_SPA_PRIMARY_NAV_PATHS: tuple[str, ...] = (
    "/v1/parties",
    "/v1/tenders",
    "/v1/flags",
    "/v1/facets",
    "/v1/map/states",
    "/v1/facets",
    "/v1/graph/subgraph?limit=50",
    "/v1/stories",
    "/v1/sources",
    "/v1/facets",
)

# Product defaults (conftest sets API_RATE_LIMIT_ENABLED=false for unrelated tests).
_LEGACY_RATE_LIMIT_PER_MINUTE = 60
_PRODUCT_RATE_LIMIT_PER_MINUTE = 300


def test_api_rate_limit_field_default_is_spa_friendly() -> None:
    per_minute = Settings.model_fields["api_rate_limit_per_minute"].default
    assert per_minute == _PRODUCT_RATE_LIMIT_PER_MINUTE
    assert Settings.model_fields["api_rate_limit_enabled"].default is True


def test_default_rate_limit_allows_spa_primary_nav(
    db_connection: Connection,
) -> None:
    """Ordinary Explore→Map→Graph→Stories→Sources must not 429 under product defaults."""
    product_limit = Settings.model_fields["api_rate_limit_per_minute"].default
    assert isinstance(product_limit, int)
    assert product_limit == _PRODUCT_RATE_LIMIT_PER_MINUTE

    application = create_app(
        _settings(
            api_rate_limit_enabled=True,
            # Exercise the product Field default, not a magic literal alone.
            api_rate_limit_per_minute=product_limit,
            api_cors_origins=["http://localhost:5173"],
        )
    )

    def _override() -> Generator[Connection, None, None]:
        yield db_connection

    application.dependency_overrides[get_connection] = _override
    _override_memgraph_unavailable(application)
    client = TestClient(application)

    # Enough StrictMode-style passes to exceed the legacy 60/min ceiling while staying
    # under the product default (regression would pass on 60 if the burst were tiny).
    passes = 4
    statuses: list[int] = []
    for _ in range(passes):
        for path in _SPA_PRIMARY_NAV_PATHS:
            for _repeat in range(2):
                response = client.get(path)
                statuses.append(response.status_code)
                assert response.status_code != 429, f"{path} returned 429 under defaults"

    request_count = passes * len(_SPA_PRIMARY_NAV_PATHS) * 2
    assert request_count == len(statuses)
    assert request_count > _LEGACY_RATE_LIMIT_PER_MINUTE
    assert request_count <= product_limit
    # Limiter-only assertion: empty DB / optional query params may yield 2xx or 4xx.
    assert all(status != 429 for status in statuses)


def test_legacy_60_limit_trips_on_spa_primary_nav_burst(
    db_connection: Connection,
) -> None:
    """Same burst that product defaults allow must 429 under the old 60/min ceiling."""
    application = create_app(
        _settings(
            api_rate_limit_enabled=True,
            api_rate_limit_per_minute=_LEGACY_RATE_LIMIT_PER_MINUTE,
            api_cors_origins=["http://localhost:5173"],
        )
    )

    def _override() -> Generator[Connection, None, None]:
        yield db_connection

    application.dependency_overrides[get_connection] = _override
    _override_memgraph_unavailable(application)
    client = TestClient(application)

    saw_429 = False
    for _ in range(4):
        for path in _SPA_PRIMARY_NAV_PATHS:
            for _repeat in range(2):
                if client.get(path).status_code == 429:
                    saw_429 = True
                    break
            if saw_429:
                break
        if saw_429:
            break
    assert saw_429 is True


def test_xff_does_not_bypass_when_untrusted(
    db_connection: Connection,
) -> None:
    application = create_app(_settings(api_rate_limit_per_minute=3, api_trust_forwarded_for=False))

    def _override() -> Generator[Connection, None, None]:
        yield db_connection

    application.dependency_overrides[get_connection] = _override
    client = TestClient(application)
    for i in range(3):
        assert (
            client.get("/v1/parties", headers={"X-Forwarded-For": f"203.0.113.{i}"}).status_code
            == 200
        )
    assert client.get("/v1/parties", headers={"X-Forwarded-For": "198.51.100.1"}).status_code == 429


def test_cors_credentials_disabled() -> None:
    application = create_app(_settings(api_rate_limit_enabled=False))
    cors = [
        m
        for m in application.user_middleware
        if getattr(m.cls, "__name__", "") == "CORSMiddleware" or "CORSMiddleware" in str(m.cls)
    ]
    assert cors
    # Starlette stores kwargs on the middleware entry.
    assert cors[0].kwargs.get("allow_credentials") is False


def test_fixed_window_limiter_unit() -> None:
    take = create_fixed_window_limiter(limit=2, window_seconds=60, max_keys=10)
    assert take("a", now=0.0) == (True, 0)
    assert take("a", now=1.0) == (True, 0)
    allowed, retry = take("a", now=2.0)
    assert allowed is False
    assert retry >= 1
    assert take("a", now=60.0)[0] is True


def test_client_key_ignores_xff_by_default() -> None:
    from starlette.requests import Request

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "path": "/v1/parties",
        "raw_path": b"/v1/parties",
        "root_path": "",
        "scheme": "http",
        "query_string": b"",
        "headers": [(b"x-forwarded-for", b"203.0.113.9")],
        "client": ("127.0.0.1", 12345),
        "server": ("test", 80),
    }
    request = Request(scope)
    assert client_key(request, trust_forwarded_for=False) == "127.0.0.1"
    assert client_key(request, trust_forwarded_for=True) == "203.0.113.9"
