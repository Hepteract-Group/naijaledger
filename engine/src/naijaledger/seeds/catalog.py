"""Approved initial source catalog for registry seeding (E2.3).

Content-sampled 2026-07-08 — see specs/0005-state-ocds-portal-audit.md.
Roles: specs/0039-federal-discovery-rescope.md (`ingest_role`).
Fetch today archives *only* this URL (no link-following yet). Leaf pages must contain
award/tender/contract rows; catalog pages (Lagos/Jigawa PDF indexes) need E3.4 discovery.
"""

from datetime import timedelta

from naijaledger.sources.models import SourceCreate
from naijaledger.sources.types import IngestRole

SEED_ADDED_BY = "seed:e2.3"
SEED_APPROVED_BY = "human:decision-brief-2026-07-07"
NASS_SEED_ADDED_BY = "seed:stories-enhancer-0053"
QUARTERLY_REPORTS_SEED_ADDED_BY = "seed:budget-quarterly-0059"

# Roles that may enter the approved fetch schedule (spec 0039).
SEED_AUTO_APPROVE_ROLES: frozenset[IngestRole] = frozenset({"leaf", "catalog"})


def seed_entry_stays_proposed(entry: SourceCreate) -> bool:
    """OCP seeds without a signed approval stay proposed. NASS seeds stay
    proposed until the founder approval recorded on the catalog entry. Quarterly
    budget reports stay proposed until a maintainer records approval the same way."""
    if entry.approved_by is not None:
        return False
    if entry.name.startswith("OCP Data Registry"):
        return True
    return entry.added_by in {NASS_SEED_ADDED_BY, QUARTERLY_REPORTS_SEED_ADDED_BY}


_FEDERAL_SOURCES: list[SourceCreate] = [
    SourceCreate(
        name="Nigeria Open Contracting Portal (NOCOPO) — Open Data",
        jurisdiction="federal",
        category="procurement",
        url="https://nocopo.bpp.gov.ng/Open-Data",
        fetch_method="playwright",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
    ),
    SourceCreate(
        name="Budget Office of the Federation — Budget Documents",
        jurisdiction="federal",
        category="budget",
        url="https://budgetoffice.gov.ng/index.php/resources/internal-resources/budget-documents",
        fetch_method="http",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="catalog",
    ),
    SourceCreate(
        name="Budget Office of the Federation — Quarterly Budget Implementation Reports",
        jurisdiction="federal",
        category="budget",
        url=(
            "https://budgetoffice.gov.ng/index.php/resources/internal-resources/"
            "reports/quarterly-budget-implementation"
        ),
        fetch_method="http",
        format="html",
        expected_cadence=timedelta(days=90),
        added_by=QUARTERLY_REPORTS_SEED_ADDED_BY,
        ingest_role="catalog",
    ),
    SourceCreate(
        name="NEITI — Documents library",
        jurisdiction="federal",
        category="other",
        url="https://neiti.gov.ng/documents/all",
        fetch_method="http",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="catalog",
    ),
    SourceCreate(
        name="OpenStates.ng",
        jurisdiction="federal",
        category="other",
        url="https://openstates.ng/",
        fetch_method="http",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="discovery_ui",
    ),
    SourceCreate(
        # Opt-in news CLI only. fetch_method=manual and cadence unset keep these
        # off make fetch-sources and enqueue_due_fetch_jobs (generic HTTP follows
        # redirects with no outlet allowlist).
        name="Punch Newspapers (Stories enhancer)",
        jurisdiction="federal",
        category="other",
        url="https://rss.punchng.com/v1/category/latest_news",
        fetch_method="manual",
        format="html",
        expected_cadence=None,
        added_by=SEED_ADDED_BY,
        ingest_role="catalog",
    ),
    SourceCreate(
        name="Vanguard Newspapers (Stories enhancer)",
        jurisdiction="federal",
        category="other",
        url="https://www.vanguardngr.com/feed/",
        fetch_method="manual",
        format="html",
        expected_cadence=None,
        added_by=SEED_ADDED_BY,
        ingest_role="catalog",
    ),
    SourceCreate(
        name="CAC Beneficial Ownership Register",
        jurisdiction="federal",
        category="company",
        url="https://bor.cac.gov.ng/",
        fetch_method="scrapling",
        format="html",
        expected_cadence=timedelta(days=30),
        added_by=SEED_ADDED_BY,
        ingest_role="search_ui",
    ),
]

_STATE_PROCUREMENT_SOURCES: list[SourceCreate] = [
    SourceCreate(
        name="Lagos State Public Procurement Agency — Registered Awards",
        jurisdiction="state",
        region="Lagos",
        category="procurement",
        url="https://www.lagosppa.gov.ng/registered-awards/",
        fetch_method="scrapling",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="catalog",
    ),
    SourceCreate(
        name="Kaduna State Open Contracting Portal",
        jurisdiction="state",
        region="Kaduna",
        category="procurement",
        url="https://www.ocds.kdsg.gov.ng/Projects",
        fetch_method="scrapling",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
    ),
    SourceCreate(
        name="Ekiti State Open Contracting Portal",
        jurisdiction="state",
        region="Ekiti",
        category="procurement",
        url="https://ocdsportal.azurewebsites.net/Home/Procurements",
        fetch_method="scrapling",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
    ),
    SourceCreate(
        # Spec 0050 / #190 — paginated list cards; ₦0 stored as zero; no contractor on list.
        name="Adamawa State Open Contracting Portal",
        jurisdiction="state",
        region="Adamawa",
        category="procurement",
        url="https://ocdsbpp.adamawastate.gov.ng/projects",
        fetch_method="scrapling",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:issue-190",
    ),
    SourceCreate(
        name="Gombe State Due Process Portal",
        jurisdiction="state",
        region="Gombe",
        category="procurement",
        url="https://project.dueprocess.gm.gov.ng/projects",
        fetch_method="playwright",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
    ),
    SourceCreate(
        name="Jigawa State Open Contracting Portal",
        jurisdiction="state",
        region="Jigawa",
        category="procurement",
        url="https://dueprocess.jigawastate.gov.ng/contracts",
        fetch_method="scrapling",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="catalog",
    ),
    SourceCreate(
        name="Anambra State Public Procurement Portal",
        jurisdiction="state",
        region="Anambra",
        category="procurement",
        url="https://eprocure.bpp.an.gov.ng/awarded_contracts.php",
        fetch_method="scrapling",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
    ),
    SourceCreate(
        # Live HTML leaf (spec 0044). Not an alias of award_publication.php —
        # that page is a separate, malformed table. OCP bulk URL stays separate.
        name="Osun State e-Procurement — Awarded Contracts",
        jurisdiction="state",
        region="Osun",
        category="procurement",
        url="https://egp.osunstate.gov.ng/awarded_contracts.php",
        fetch_method="scrapling",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
    ),
    SourceCreate(
        # Spec 0049 / #191 — Inertia data-page-data awards (amounts present 2026-12-11).
        name="Benue State Procurement Portal",
        jurisdiction="state",
        region="Benue",
        category="procurement",
        url="https://procurement.benuestate.gov.ng/all-awards/",
        fetch_method="scrapling",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:issue-191",
    ),
    SourceCreate(
        # Spec 0047 / #296 — static HTML awards table (Status header cell omitted in body).
        name="Kogi State e-Procurement — Awarded Contracts",
        jurisdiction="state",
        region="Kogi",
        category="procurement",
        url="https://eproc.bpp.kg.gov.ng/award_contract_.php",
        fetch_method="scrapling",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:issue-296",
    ),
    SourceCreate(
        # Spec 0048 / #297 — homepage contract-award publications only (no OCID).
        name="Sokoto State e-Procurement — Contract Award Publications",
        jurisdiction="state",
        region="Sokoto",
        category="procurement",
        url="https://eprocure.bppppp.sk.gov.ng/",
        fetch_method="scrapling",
        format="html",
        expected_cadence=timedelta(days=7),
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:issue-297",
    ),
]

# Open Contracting Partnership Data Registry bulk files (spec 0041 / #203).
# expected_cadence unset so enqueue_due_fetch_jobs does not queue unsupported api fetches.
_OCP_STATE_BULK_SOURCES: list[SourceCreate] = [
    SourceCreate(
        name="OCP Data Registry — Abia awards",
        jurisdiction="state",
        region="Abia",
        category="procurement",
        url="https://data.open-contracting.org/en/publication/107/download?name=full.jsonl.gz",
        fetch_method="api",
        format="json",
        expected_cadence=None,
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:issue-203",
    ),
    SourceCreate(
        # OCP pub 127 (PDDL). Live AJAX leaf stays separate (#189/#246); this is
        # the bulk honesty path when the portal shell returns 0 OCIDs (#295).
        name="OCP Data Registry — Anambra awards",
        jurisdiction="state",
        region="Anambra",
        category="procurement",
        url="https://data.open-contracting.org/en/publication/127/download?name=full.jsonl.gz",
        fetch_method="api",
        format="json",
        expected_cadence=None,
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:issue-295",
    ),
    SourceCreate(
        name="OCP Data Registry — Cross River awards",
        jurisdiction="state",
        region="Cross River",
        category="procurement",
        url="https://data.open-contracting.org/en/publication/105/download?name=full.jsonl.gz",
        fetch_method="api",
        format="json",
        expected_cadence=None,
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:issue-203",
    ),
    SourceCreate(
        name="OCP Data Registry — Ebonyi awards",
        jurisdiction="state",
        region="Ebonyi",
        category="procurement",
        url="https://data.open-contracting.org/en/publication/86/download?name=full.jsonl.gz",
        fetch_method="api",
        format="json",
        expected_cadence=None,
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:issue-203",
    ),
    SourceCreate(
        name="OCP Data Registry — Edo awards",
        jurisdiction="state",
        region="Edo",
        category="procurement",
        url="https://data.open-contracting.org/en/publication/102/download?name=full.jsonl.gz",
        fetch_method="api",
        format="json",
        expected_cadence=None,
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:issue-203",
    ),
    SourceCreate(
        name="OCP Data Registry — Enugu awards",
        jurisdiction="state",
        region="Enugu",
        category="procurement",
        url="https://data.open-contracting.org/en/publication/104/download?name=full.jsonl.gz",
        fetch_method="api",
        format="json",
        expected_cadence=None,
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:issue-203",
    ),
    SourceCreate(
        name="OCP Data Registry — Gombe awards",
        jurisdiction="state",
        region="Gombe",
        category="procurement",
        url="https://data.open-contracting.org/en/publication/103/download?name=full.jsonl.gz",
        fetch_method="api",
        format="json",
        expected_cadence=None,
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:issue-203",
    ),
    SourceCreate(
        name="OCP Data Registry — Osun awards",
        jurisdiction="state",
        region="Osun",
        category="procurement",
        url="https://data.open-contracting.org/en/publication/118/download?name=full.jsonl.gz",
        fetch_method="api",
        format="json",
        expected_cadence=None,
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:issue-203",
    ),
    SourceCreate(
        name="OCP Data Registry — Oyo awards",
        jurisdiction="state",
        region="Oyo",
        category="procurement",
        url="https://data.open-contracting.org/en/publication/106/download?name=full.jsonl.gz",
        fetch_method="api",
        format="json",
        expected_cadence=None,
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:founder-2026-12-11",
    ),
    SourceCreate(
        name="OCP Data Registry — Plateau awards",
        jurisdiction="state",
        region="Plateau",
        category="procurement",
        url="https://data.open-contracting.org/en/publication/125/download?name=full.jsonl.gz",
        fetch_method="api",
        format="json",
        expected_cadence=None,
        added_by=SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:founder-2026-12-11",
    ),
]

# Stories enhancer seeds (spec 0053). sources.category stays "other".
# These URLs are cited public leaves, not Budget Office finance sources.
# Founder approval 2026-12-12: docs/licences/nass-loan-budget.md
_NASS_ENHANCER_SOURCES: list[SourceCreate] = [
    SourceCreate(
        name="NASS Senate (Stories enhancer — loans/budgets)",
        jurisdiction="federal",
        category="other",
        url="https://nass.gov.ng/documents/download/11040",
        fetch_method="http",
        format="pdf",
        expected_cadence=timedelta(days=7),
        added_by=NASS_SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:founder-2026-12-12",
    ),
    SourceCreate(
        name="NASS House (Stories enhancer — loans/budgets)",
        jurisdiction="federal",
        category="other",
        url="https://nass.gov.ng/documents/download/11165",
        fetch_method="http",
        format="pdf",
        expected_cadence=timedelta(days=7),
        added_by=NASS_SEED_ADDED_BY,
        ingest_role="leaf",
        approved_by="human:founder-2026-12-12",
    ),
]

SEED_CATALOG: list[SourceCreate] = (
    _FEDERAL_SOURCES + _STATE_PROCUREMENT_SOURCES + _OCP_STATE_BULK_SOURCES + _NASS_ENHANCER_SOURCES
)
