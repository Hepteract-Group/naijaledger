from fastapi import APIRouter

from naijaledger.api.v1 import (
    analytics,
    awards,
    budget_lines,
    contracts,
    export,
    facets,
    flags,
    graph,
    map_states,
    parties,
    payments,
    site_evidence,
    sources,
    stories,
    tenders,
)

router = APIRouter()
router.include_router(sources.router)
router.include_router(parties.router)
router.include_router(tenders.router)
router.include_router(awards.router)
router.include_router(site_evidence.router)
router.include_router(contracts.router)
router.include_router(payments.router)
router.include_router(budget_lines.router)
router.include_router(flags.router)
router.include_router(facets.router)
router.include_router(map_states.router)
router.include_router(analytics.router)
router.include_router(graph.router)
router.include_router(stories.router)
router.include_router(export.router)
