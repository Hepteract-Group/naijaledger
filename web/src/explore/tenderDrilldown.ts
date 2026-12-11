import { fetchAwards, type PublicAward } from "../api/awards";
import { fetchParty } from "../api/parties";
import { fetchSubjectProvenance, type PublicProvenance } from "../api/provenance";
import {
  fetchTenderJourney,
  type PublicJourneyAward,
  type PublicJourneyContract,
  type PublicTender,
} from "../api/tenders";
import { formatMoneyFromKobo } from "../money/format";

/** Visible empty themes after a successful check — never invent values. */
export const EMPTY_ARCHIVE_LABEL = "Not in this archive yet";

/** Endpoint missing / failed — do not claim the archive is empty. */
export const UNAVAILABLE_LABEL = "Not available yet";

export type AwardStripItem = {
  id: string;
  awardedAtLabel: string;
  supplierName: string;
  supplierRoles: string[];
  valueLabel: string | null;
  placeAddress: string | null;
  communitySightingsLabel: string;
  corroboratedSightings: boolean;
};

export type TenderDrilldownView = {
  agencyName: string | null;
  agencyRoles: string[];
  ocid: string | null;
  awards: AwardStripItem[];
  /** True when awards list/journey responded (even if empty). */
  awardsApiReady: boolean;
  contractLabel: string;
  /** OCDS/contract lifecycle status when known — not portal listing status. */
  statusLabel: string;
  /** Portal-declared listing status (human-readable when known). */
  portalStatusLabel: string;
  /** Portal publication date (ISO) when known; empty-archive honesty otherwise. */
  publicationDateLabel: string;
  /** Portal contractor class when known; empty-archive honesty otherwise. */
  portalClassLabel: string;
  /** Bidding window when known; empty archive label otherwise (not contract period). */
  biddingWindowLabel: string;
  /** Live edges from journey or `/provenance`; null when API unavailable. */
  provenance: PublicProvenance | null;
  provenanceApiReady: boolean;
};

function dateOnly(value: string | null | undefined): string | null {
  if (!value) {
    return null;
  }
  const date = value.slice(0, 10);
  return date || null;
}

export function formatBiddingWindowSlot(
  opensAt: string | null | undefined,
  closesAt: string | null | undefined,
): string {
  const opens = dateOnly(opensAt);
  const closes = dateOnly(closesAt);
  if (!opens && !closes) {
    return EMPTY_ARCHIVE_LABEL;
  }
  if (opens && closes) {
    return `Bidding window ${opens} → ${closes}`;
  }
  if (opens) {
    return `Bidding opens ${opens}`;
  }
  return `Bidding closes ${closes}`;
}

/** @deprecated use formatBiddingWindowSlot */
export const formatDurationSlot = formatBiddingWindowSlot;

export function formatContractSlot(contracts: PublicJourneyContract[]): string {
  if (!contracts.length) {
    return EMPTY_ARCHIVE_LABEL;
  }
  const first = contracts[0];
  const signed = dateOnly(first.signed_at);
  const extra = contracts.length > 1 ? ` · +${contracts.length - 1} more` : "";
  if (signed) {
    return `Signed ${signed}${extra}`;
  }
  return `On file${extra}`;
}

/** Contract lifecycle status only — portal listing status has its own slot. */
export function formatStatusSlot(contracts: PublicJourneyContract[]): string {
  for (const contract of contracts) {
    const status = contract.status?.trim();
    if (status) {
      return status;
    }
  }
  return EMPTY_ARCHIVE_LABEL;
}

export function formatPortalFieldSlot(value: string | null | undefined): string {
  const trimmed = value?.trim();
  if (trimmed) {
    return trimmed;
  }
  return EMPTY_ARCHIVE_LABEL;
}

export function formatAwardDateLabel(awardedAt: string | null | undefined): string {
  return dateOnly(awardedAt) ?? EMPTY_ARCHIVE_LABEL;
}

export function formatAwardValue(
  amount: number | null,
  currency: string,
  retrievedOn?: string | null,
): string | null {
  const asOf = retrievedOn ? dateOnly(retrievedOn) : null;
  return formatMoneyFromKobo(amount, currency, { retrievedOn: asOf });
}

export function mapJourneyAwards(
  awards: PublicJourneyAward[],
  tenderRetrievedOn?: string | null,
): AwardStripItem[] {
  return awards.map((award) => ({
    id: award.id,
    awardedAtLabel: formatAwardDateLabel(award.awarded_at),
    supplierName: award.supplier.canonical_name.trim() || EMPTY_ARCHIVE_LABEL,
    supplierRoles: award.supplier.roles ?? [],
    // Journey DTO has no per-award retrieval date; reuse tender archive date when present.
    valueLabel: formatAwardValue(award.value_amount, award.currency, tenderRetrievedOn),
    placeAddress: award.place_address?.trim() || null,
    communitySightingsLabel: "No community sightings yet",
    corroboratedSightings: false,
  }));
}

async function mapListedAwards(awards: PublicAward[]): Promise<AwardStripItem[]> {
  return Promise.all(
    awards.map(async (award) => {
      let supplierName = EMPTY_ARCHIVE_LABEL;
      let supplierRoles: string[] = [];
      try {
        const party = await fetchParty(award.supplier_id);
        const name = party.canonical_name.trim();
        if (name) {
          supplierName = name;
        }
        supplierRoles = party.roles ?? [];
      } catch {
        /* keep empty label — never invent a supplier */
      }
      return {
        id: award.id,
        awardedAtLabel: formatAwardDateLabel(award.awarded_at),
        supplierName,
        supplierRoles,
        valueLabel: formatAwardValue(award.value_amount, award.currency, award.ocp_retrieved_on),
        placeAddress: award.place_address?.trim() || null,
        communitySightingsLabel:
          award.community_sightings_label ?? "No community sightings yet",
        corroboratedSightings: Boolean(award.corroborated_sightings),
      };
    }),
  );
}

/**
 * Prefer journey DTO (#227). Fall back to party GET + optional awards list.
 * Missing APIs → unavailable labels; empty successful payloads → archive-empty labels.
 */
export async function resolveTenderDrilldown(tender: PublicTender): Promise<TenderDrilldownView> {
  const biddingWindowLabel = formatBiddingWindowSlot(
    tender.bidding_opens_at,
    tender.bidding_closes_at,
  );

  try {
    const journey = await fetchTenderJourney(tender.id);
    const portalStatus = journey.tender.portal_status ?? tender.portal_status;
    const publicationDate = journey.tender.publication_date ?? tender.publication_date;
    const portalClass = journey.tender.portal_class ?? tender.portal_class;
    let awards = mapJourneyAwards(
      journey.awards,
      journey.tender.ocp_retrieved_on ?? tender.ocp_retrieved_on,
    );
    try {
      const listed = await fetchAwards({ tender_id: tender.id, limit: 50 });
      const byId = new Map(listed.items.map((award) => [award.id, award]));
      awards = awards.map((item) => {
        const award = byId.get(item.id);
        if (!award) {
          return item;
        }
        return {
          ...item,
          placeAddress: award.place_address?.trim() || item.placeAddress,
          communitySightingsLabel:
            award.community_sightings_label ?? item.communitySightingsLabel,
          corroboratedSightings: Boolean(award.corroborated_sightings),
        };
      });
    } catch {
      /* keep journey awards without sightings enrichment */
    }
    return {
      agencyName: journey.agency.canonical_name.trim() || null,
      agencyRoles: journey.agency.roles ?? [],
      ocid: journey.tender.ocid ?? tender.ocid,
      awards,
      awardsApiReady: true,
      contractLabel: formatContractSlot(journey.contracts),
      statusLabel: formatStatusSlot(journey.contracts),
      portalStatusLabel: formatPortalFieldSlot(portalStatus),
      publicationDateLabel: formatPortalFieldSlot(publicationDate),
      portalClassLabel: formatPortalFieldSlot(portalClass),
      biddingWindowLabel: formatBiddingWindowSlot(
        journey.tender.bidding_opens_at ?? tender.bidding_opens_at,
        journey.tender.bidding_closes_at ?? tender.bidding_closes_at,
      ),
      provenance: journey.provenance,
      provenanceApiReady: true,
    };
  } catch {
    /* journey missing or failed — fall through */
  }

  let agencyName: string | null = null;
  let agencyRoles: string[] = [];
  try {
    const party = await fetchParty(tender.agency_id);
    agencyName = party.canonical_name.trim() || null;
    agencyRoles = party.roles ?? [];
  } catch {
    agencyName = null;
    agencyRoles = [];
  }

  let awards: AwardStripItem[] = [];
  let awardsApiReady = false;
  try {
    const page = await fetchAwards({ tender_id: tender.id, limit: 50 });
    awardsApiReady = true;
    const scoped = page.items.filter((award) => award.tender_id === tender.id);
    awards = await mapListedAwards(scoped);
  } catch {
    awardsApiReady = false;
  }

  let provenance: PublicProvenance | null = null;
  let provenanceApiReady = false;
  try {
    provenance = await fetchSubjectProvenance("tender", tender.id);
    provenanceApiReady = true;
  } catch {
    provenanceApiReady = false;
  }

  return {
    agencyName,
    agencyRoles,
    ocid: tender.ocid,
    awards,
    awardsApiReady,
    // Journey not obtained — do not claim contracts/status are absent from the archive.
    contractLabel: UNAVAILABLE_LABEL,
    statusLabel: UNAVAILABLE_LABEL,
    // Portal listing fields live on the tender DTO even when journey fails.
    portalStatusLabel: formatPortalFieldSlot(tender.portal_status),
    publicationDateLabel: formatPortalFieldSlot(tender.publication_date),
    portalClassLabel: formatPortalFieldSlot(tender.portal_class),
    biddingWindowLabel,
    provenance,
    provenanceApiReady,
  };
}
