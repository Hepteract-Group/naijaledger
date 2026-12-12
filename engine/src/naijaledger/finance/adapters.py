"""Source-URL keyed adapters: archived bytes → OCDS release package or budget load."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from naijaledger.finance.award_registers import (
    jigawa_xlsx_to_ocds_package,
    lagos_pdf_to_ocds_package,
)
from naijaledger.finance.html_portal import (
    adamawa_html_to_ocds_package,
    anambra_html_to_ocds_package,
    benue_html_to_ocds_package,
    ekiti_html_to_ocds_package,
    kogi_html_to_ocds_package,
    osun_html_to_ocds_package,
    sokoto_html_to_ocds_package,
)
from naijaledger.finance.ocds import OcdsNormalizeError, normalize_ocds_document
from naijaledger.sources.types import SourceFormat

ToPackageFn = Callable[..., dict[str, Any]]
LoadKind = Literal["ocds", "budget"]
LoadIdentity = Literal["legacy", "ocp"]

EKITI_URL = "https://ocdsportal.azurewebsites.net/Home/Procurements"
ANAMBRA_URL = "https://eprocure.bpp.an.gov.ng/awarded_contracts.php"
OSUN_URL = "https://egp.osunstate.gov.ng/awarded_contracts.php"
KOGI_URL = "https://eproc.bpp.kg.gov.ng/award_contract_.php"
SOKOTO_URL = "https://eprocure.bppppp.sk.gov.ng/"
BENUE_URL = "https://procurement.benuestate.gov.ng/all-awards/"
ADAMAWA_URL = "https://ocdsbpp.adamawastate.gov.ng/projects"
LAGOS_URL = "https://www.lagosppa.gov.ng/registered-awards/"
JIGAWA_URL = "https://dueprocess.jigawastate.gov.ng/contracts"
BUDGET_OFFICE_URL = (
    "https://budgetoffice.gov.ng/index.php/resources/internal-resources/budget-documents"
)


@dataclass(frozen=True, slots=True)
class AdapterSpec:
    adapter_id: str
    method_version: str
    formats: frozenset[SourceFormat]
    load_kind: LoadKind = "ocds"
    identity: LoadIdentity = "legacy"
    to_package: ToPackageFn | None = None


def _ocds_json_to_package(data: bytes, *, max_rows: int | None = None) -> dict[str, Any]:
    import json

    raw = json.loads(data.decode("utf-8"))
    if isinstance(raw, dict) and isinstance(raw.get("releases"), list):
        package: dict[str, Any] = raw
    elif isinstance(raw, dict) and "ocid" in raw:
        package = {"releases": [raw]}
    else:
        raise OcdsNormalizeError("JSON is neither a release nor a release package")
    normalize_ocds_document(package)
    if max_rows is not None:
        package = {**package, "releases": list(package.get("releases") or [])[:max_rows]}
    return package


def _ekiti_to_package(data: bytes, *, max_rows: int | None = None) -> dict[str, Any]:
    return ekiti_html_to_ocds_package(data, max_rows=max_rows)


def _anambra_to_package(data: bytes, *, max_rows: int | None = None) -> dict[str, Any]:
    return anambra_html_to_ocds_package(data, max_rows=max_rows)


def _osun_to_package(data: bytes, *, max_rows: int | None = None) -> dict[str, Any]:
    return osun_html_to_ocds_package(data, max_rows=max_rows)


def _kogi_to_package(data: bytes, *, max_rows: int | None = None) -> dict[str, Any]:
    return kogi_html_to_ocds_package(data, max_rows=max_rows)


def _sokoto_to_package(data: bytes, *, max_rows: int | None = None) -> dict[str, Any]:
    return sokoto_html_to_ocds_package(data, max_rows=max_rows)


def _benue_to_package(data: bytes, *, max_rows: int | None = None) -> dict[str, Any]:
    return benue_html_to_ocds_package(data, max_rows=max_rows)


def _adamawa_to_package(data: bytes, *, max_rows: int | None = None) -> dict[str, Any]:
    return adamawa_html_to_ocds_package(data, max_rows=max_rows)


def _lagos_to_package(data: bytes, *, max_rows: int | None = None) -> dict[str, Any]:
    return lagos_pdf_to_ocds_package(data, max_rows=max_rows)


def _jigawa_to_package(data: bytes, *, max_rows: int | None = None) -> dict[str, Any]:
    return jigawa_xlsx_to_ocds_package(data, max_rows=max_rows)


ADAPTERS_BY_URL: dict[str, AdapterSpec] = {
    EKITI_URL.rstrip("/"): AdapterSpec(
        adapter_id="ekiti-html-table",
        method_version="ekiti-html-table-4",
        formats=frozenset({"html"}),
        load_kind="ocds",
        identity="legacy",
        to_package=_ekiti_to_package,
    ),
    ANAMBRA_URL.rstrip("/"): AdapterSpec(
        adapter_id="anambra-html-table",
        method_version="anambra-html-table-2",
        formats=frozenset({"html"}),
        load_kind="ocds",
        # Same as Osun: stamp live_portal so ocp-load (pub 127) cannot overwrite amounts.
        identity="ocp",
        to_package=_anambra_to_package,
    ),
    OSUN_URL.rstrip("/"): AdapterSpec(
        adapter_id="osun-html-awarded-contracts",
        method_version="osun-html-awarded-contracts-3",
        formats=frozenset({"html"}),
        load_kind="ocds",
        identity="ocp",
        to_package=_osun_to_package,
    ),
    KOGI_URL.rstrip("/"): AdapterSpec(
        adapter_id="kogi-html-awarded-contracts",
        method_version="kogi-html-awarded-contracts-2",
        formats=frozenset({"html"}),
        load_kind="ocds",
        identity="legacy",
        to_package=_kogi_to_package,
    ),
    SOKOTO_URL.rstrip("/"): AdapterSpec(
        adapter_id="sokoto-html-award-publications",
        method_version="sokoto-html-award-publications-1",
        formats=frozenset({"html"}),
        load_kind="ocds",
        identity="legacy",
        to_package=_sokoto_to_package,
    ),
    BENUE_URL.rstrip("/"): AdapterSpec(
        adapter_id="benue-data-page-awards",
        method_version="benue-data-page-awards-1",
        formats=frozenset({"html"}),
        load_kind="ocds",
        identity="legacy",
        to_package=_benue_to_package,
    ),
    ADAMAWA_URL.rstrip("/"): AdapterSpec(
        adapter_id="adamawa-html-projects",
        method_version="adamawa-html-projects-1",
        formats=frozenset({"html"}),
        load_kind="ocds",
        identity="legacy",
        to_package=_adamawa_to_package,
    ),
    LAGOS_URL.rstrip("/"): AdapterSpec(
        adapter_id="lagos-award-register",
        method_version="lagos-award-register-1",
        formats=frozenset({"pdf"}),
        load_kind="ocds",
        identity="legacy",
        to_package=_lagos_to_package,
    ),
    JIGAWA_URL.rstrip("/"): AdapterSpec(
        adapter_id="jigawa-contract-xlsx",
        method_version="jigawa-contract-xlsx-1",
        formats=frozenset({"xlsx"}),
        load_kind="ocds",
        identity="legacy",
        to_package=_jigawa_to_package,
    ),
    BUDGET_OFFICE_URL.rstrip("/"): AdapterSpec(
        adapter_id="budget-office-appropriation",
        method_version="budget-office-appropriation-1",
        formats=frozenset({"pdf"}),
        load_kind="budget",
        to_package=None,
    ),
}

GENERIC_JSON_ADAPTER = AdapterSpec(
    adapter_id="ocds-json",
    method_version="ocds-json-1",
    formats=frozenset({"json"}),
    load_kind="ocds",
    to_package=_ocds_json_to_package,
)


def normalize_source_url(url: str) -> str:
    return url.rstrip("/")


def adapter_for_source(
    *,
    source_url: str,
    document_format: SourceFormat,
) -> AdapterSpec | None:
    specific = ADAPTERS_BY_URL.get(normalize_source_url(source_url))
    if specific is not None and document_format in specific.formats:
        return specific
    if document_format == "json":
        return GENERIC_JSON_ADAPTER
    return None
