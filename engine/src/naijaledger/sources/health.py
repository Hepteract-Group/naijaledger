import hashlib
import logging
import socket
import ssl
import subprocess
from datetime import UTC, datetime
from typing import Any, TypedDict
from urllib.parse import urlparse
from uuid import UUID

import httpx
from sqlalchemy.engine import Connection

from naijaledger.config import Settings, load_settings
from naijaledger.http.client import (
    create_http_client,
    hostname_allows_insecure_tls,
    url_allows_insecure_tls,
)
from naijaledger.sources.models import SourceRecord, SourceUpdate
from naijaledger.sources.service import list_sources, update_source
from naijaledger.sources.types import HealthStatus

logger = logging.getLogger("naijaledger.health")

_BLOCKED_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})
_MAX_FINGERPRINT_BYTES = 1_048_576


class HealthProbeResult(TypedDict):
    http_status: int | None
    tls_not_after: datetime | None
    content_fingerprint: str | None
    error: str | None


class HealthCheckOutcome(TypedDict):
    source_id: UUID
    source_name: str
    url: str
    previous_status: HealthStatus
    health_status: HealthStatus
    detail: str
    schema_drift: bool


class HealthMonitorSummary(TypedDict):
    checked: int
    healthy: int
    degraded: int
    down: int
    tls_expired: int
    alerts: int


def content_fingerprint(body: bytes) -> str:
    return hashlib.sha256(body[:_MAX_FINGERPRINT_BYTES]).hexdigest()


def _is_blocked_hostname(hostname: str) -> bool:
    normalized = hostname.lower().rstrip(".")
    if normalized in _BLOCKED_HOSTS:
        return True
    return normalized.endswith(".localhost")


def validate_probe_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        msg = f"unsupported URL scheme for health probe: {parsed.scheme}"
        raise ValueError(msg)
    hostname = parsed.hostname
    if not hostname:
        msg = "URL hostname is required for health probe"
        raise ValueError(msg)
    if _is_blocked_hostname(hostname):
        msg = f"blocked hostname for health probe: {hostname}"
        raise ValueError(msg)


def _not_after_from_peer_cert(cert: dict[str, Any] | None, der: bytes | None) -> datetime | None:
    if isinstance(cert, dict):
        not_after_raw = cert.get("notAfter")
        if isinstance(not_after_raw, str):
            return datetime.strptime(not_after_raw, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=UTC)
    # CERT_NONE peer dicts are often empty; fall back to openssl on the DER bytes.
    if not der:
        return None
    try:
        completed = subprocess.run(
            ["openssl", "x509", "-inform", "DER", "-noout", "-enddate"],
            input=der,
            capture_output=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    line = completed.stdout.decode("utf-8", errors="replace").strip()
    # notAfter=Dec 10 12:00:00 2024 GMT
    if not line.startswith("notAfter="):
        return None
    stamp = line.removeprefix("notAfter=").strip()
    try:
        return datetime.strptime(stamp, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=UTC)
    except ValueError:
        return None


def fetch_tls_not_after(
    hostname: str,
    *,
    port: int = 443,
    timeout: float = 10.0,
    insecure: bool = False,
) -> datetime | None:
    # Unverified context still reads notAfter so allowlisted hosts (NOCOPO) can
    # report expiry while HTTP fetch proceeds with verify disabled.
    if insecure:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    else:
        context = ssl.create_default_context()
    try:
        with socket.create_connection((hostname, port), timeout=timeout) as sock:
            with context.wrap_socket(sock, server_hostname=hostname) as tls_sock:
                cert = tls_sock.getpeercert()
                der = tls_sock.getpeercert(binary_form=True)
    except OSError:
        return None

    return _not_after_from_peer_cert(cert if isinstance(cert, dict) else None, der)


def probe_source_url(
    url: str,
    *,
    client: httpx.Client,
    settings: Settings | None = None,
) -> HealthProbeResult:
    validate_probe_url(url)
    config = settings or load_settings()
    parsed = urlparse(url)
    insecure = url_allows_insecure_tls(url, config)
    tls_not_after: datetime | None = None
    if parsed.scheme == "https" and parsed.hostname:
        tls_not_after = fetch_tls_not_after(
            parsed.hostname,
            port=parsed.port or 443,
            insecure=insecure,
        )

    probe_client = client
    owned_client = False
    if insecure:
        # Shared monitor clients verify TLS; swap for allowlisted hosts.
        # Do not follow redirects — a hop off the allowlisted host must not
        # keep using verify=False.
        probe_client = create_http_client(config, url=url)
        owned_client = True
    try:
        try:
            response = probe_client.get(url, follow_redirects=not insecure)
        except httpx.HTTPError as exc:
            return HealthProbeResult(
                http_status=None,
                tls_not_after=tls_not_after,
                content_fingerprint=None,
                error=str(exc),
            )

        if insecure and response.is_redirect:
            return HealthProbeResult(
                http_status=response.status_code,
                tls_not_after=tls_not_after,
                content_fingerprint=None,
                error="redirect blocked for insecure-TLS allowlisted host",
            )

        final_host = urlparse(str(response.url)).hostname
        if insecure and not hostname_allows_insecure_tls(final_host, config):
            return HealthProbeResult(
                http_status=response.status_code,
                tls_not_after=tls_not_after,
                content_fingerprint=None,
                error=f"final host not on TLS allowlist: {final_host}",
            )

        body = response.content
        fingerprint = content_fingerprint(body) if body else None
        return HealthProbeResult(
            http_status=response.status_code,
            tls_not_after=tls_not_after,
            content_fingerprint=fingerprint,
            error=None,
        )
    finally:
        if owned_client:
            probe_client.close()


def derive_health_status(
    probe: HealthProbeResult,
    *,
    previous_fingerprint: str | None,
    now: datetime,
    tls_warning_days: int,
    tls_fetch_allowed: bool = False,
) -> tuple[HealthStatus, str, bool]:
    if probe["error"] is not None:
        return "down", probe["error"], False

    status_code = probe["http_status"]
    if status_code is None:
        return "down", "no HTTP status returned", False
    if status_code >= 500:
        return "down", f"HTTP {status_code}", False

    # Allowlisted expired TLS is only a soft signal after a successful probe.
    if probe["tls_not_after"] is not None and probe["tls_not_after"] <= now:
        if tls_fetch_allowed and status_code < 400:
            return (
                "degraded",
                "TLS certificate expired; fetch allowed (HTTP_INSECURE_TLS_HOSTS)",
                False,
            )
        if not tls_fetch_allowed:
            return "tls_expired", "TLS certificate has expired", False

    schema_drift = False
    if (
        previous_fingerprint is not None
        and probe["content_fingerprint"] is not None
        and probe["content_fingerprint"] != previous_fingerprint
    ):
        schema_drift = True

    if status_code >= 400:
        return "degraded", f"HTTP {status_code}", schema_drift

    if probe["tls_not_after"] is not None:
        days_left = (probe["tls_not_after"] - now).days
        if days_left <= tls_warning_days:
            return "degraded", f"TLS certificate expires in {days_left} days", schema_drift

    if schema_drift:
        return "degraded", "schema/content fingerprint drift detected", True

    return "healthy", "reachable", schema_drift


def emit_health_alert(outcome: HealthCheckOutcome) -> None:
    if outcome["health_status"] == "healthy":
        logger.info(
            "source healthy: %s (%s)",
            outcome["source_name"],
            outcome["url"],
        )
        return

    logger.warning(
        "SOURCE HEALTH ALERT [%s] %s (%s): %s",
        outcome["health_status"].upper(),
        outcome["source_name"],
        outcome["url"],
        outcome["detail"],
    )


def check_source_health(
    connection: Connection,
    source: SourceRecord,
    *,
    client: httpx.Client,
    now: datetime,
    tls_warning_days: int,
    settings: Settings | None = None,
) -> HealthCheckOutcome:
    config = settings or load_settings()
    probe = probe_source_url(source.url, client=client, settings=config)
    health_status, detail, schema_drift = derive_health_status(
        probe,
        previous_fingerprint=source.schema_fingerprint,
        now=now,
        tls_warning_days=tls_warning_days,
        tls_fetch_allowed=url_allows_insecure_tls(source.url, config),
    )

    fingerprint = probe["content_fingerprint"]
    if source.schema_fingerprint is None and fingerprint is not None:
        update_source(
            connection,
            source.id,
            SourceUpdate(health_status=health_status, schema_fingerprint=fingerprint),
        )
    else:
        update_source(connection, source.id, SourceUpdate(health_status=health_status))

    return HealthCheckOutcome(
        source_id=source.id,
        source_name=source.name,
        url=source.url,
        previous_status=source.health_status,
        health_status=health_status,
        detail=detail,
        schema_drift=schema_drift,
    )


def run_health_monitor(
    connection: Connection,
    *,
    client: httpx.Client | None = None,
    now: datetime | None = None,
    tls_warning_days: int = 30,
) -> HealthMonitorSummary:
    checked_at = now or datetime.now(tz=UTC)
    owned_client = client is None
    http_client = client or create_http_client()

    summary: HealthMonitorSummary = {
        "checked": 0,
        "healthy": 0,
        "degraded": 0,
        "down": 0,
        "tls_expired": 0,
        "alerts": 0,
    }

    try:
        sources = list_sources(connection, status="approved")
        for source in sources:
            outcome = check_source_health(
                connection,
                source,
                client=http_client,
                now=checked_at,
                tls_warning_days=tls_warning_days,
            )
            summary["checked"] += 1
            if outcome["health_status"] == "healthy":
                summary["healthy"] += 1
            elif outcome["health_status"] == "degraded":
                summary["degraded"] += 1
            elif outcome["health_status"] == "down":
                summary["down"] += 1
            elif outcome["health_status"] == "tls_expired":
                summary["tls_expired"] += 1
            if outcome["health_status"] != "healthy":
                summary["alerts"] += 1
            emit_health_alert(outcome)
    finally:
        if owned_client:
            http_client.close()

    return summary
