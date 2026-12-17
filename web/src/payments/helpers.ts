import type { PublicContract } from "../api/contracts";
import type { PublicPayment } from "../api/payments";
import { compareDisplayLabels } from "../explore/sortOptions";
import { formatAmountFromKobo } from "../money/format";

export const PAYMENTS_PAGE_SIZE = 50;
export const BLANK = "—";
export const GOVSPEND_PREFIX = "govspend:";
export const GOVSPEND_CREDIT = "BudgIT GovSpend";

export type PaymentsListFilters = {
  q: string;
  agencyId: string;
  beneficiaryId: string;
  sourceRefPrefix: string;
  offset: number;
};

export function parseOffset(value: string | null): number {
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < 0) {
    return 0;
  }
  return parsed;
}

export function parsePaymentsFilters(params: URLSearchParams): PaymentsListFilters {
  return {
    q: params.get("q") ?? "",
    agencyId: params.get("agency_id")?.trim() ?? "",
    beneficiaryId: params.get("beneficiary_id")?.trim() ?? "",
    sourceRefPrefix: params.get("source_ref_prefix")?.trim() ?? "",
    offset: parseOffset(params.get("offset")),
  };
}

export function hasPaymentsFilters(filters: PaymentsListFilters): boolean {
  return Boolean(
    filters.q.trim() || filters.agencyId || filters.beneficiaryId || filters.sourceRefPrefix,
  );
}

/** Day label in UTC so a midnight archive stamp does not shift the calendar day. */
export function formatPaidDay(value: string | null | undefined): string {
  const trimmed = value?.trim();
  if (!trimmed) {
    return BLANK;
  }
  const date = new Date(trimmed);
  if (Number.isNaN(date.getTime())) {
    return BLANK;
  }
  return date.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

export function formatPaymentAmount(amount: number, currency: string): string {
  return formatAmountFromKobo(amount, currency);
}

export function isGovspendRef(sourceRef: string | null | undefined): boolean {
  return Boolean(sourceRef?.startsWith(GOVSPEND_PREFIX));
}

export function paymentSourceLabel(sourceRef: string | null | undefined): string {
  if (isGovspendRef(sourceRef)) {
    return GOVSPEND_CREDIT;
  }
  const trimmed = sourceRef?.trim();
  return trimmed || BLANK;
}

export function sourcePrefixOf(sourceRef: string | null | undefined): string | null {
  const trimmed = sourceRef?.trim();
  if (!trimmed) {
    return null;
  }
  const colon = trimmed.indexOf(":");
  if (colon <= 0) {
    return null;
  }
  return trimmed.slice(0, colon + 1);
}

export function sourcePrefixLabel(prefix: string): string {
  if (prefix === GOVSPEND_PREFIX) {
    return GOVSPEND_CREDIT;
  }
  return prefix;
}

/** Build Source filter options from prefixes that exist in the archive. Never invent. */
export function sourceFilterOptionsFromPrefixes(
  prefixes: readonly string[],
  selectedPrefix: string,
): { value: string; label: string }[] {
  const unique = new Set<string>();
  for (const prefix of prefixes) {
    const trimmed = prefix.trim();
    if (trimmed) {
      unique.add(trimmed);
    }
  }
  if (selectedPrefix) {
    unique.add(selectedPrefix);
  }
  const sorted = [...unique].sort(compareDisplayLabels);
  return [
    { value: "", label: "All sources" },
    ...sorted.map((prefix) => ({ value: prefix, label: sourcePrefixLabel(prefix) })),
  ];
}

export function partyNameOrBlank(
  partyId: string | null | undefined,
  names: Readonly<Record<string, string>>,
): string {
  if (!partyId) {
    return BLANK;
  }
  const name = names[partyId]?.trim();
  return name || BLANK;
}

export function contractSlot(
  contractId: string | null | undefined,
  contract: Pick<PublicContract, "status" | "signed_at"> | null,
): string {
  if (!contractId || !contract) {
    return BLANK;
  }
  const parts: string[] = [];
  const status = contract.status?.trim();
  if (status) {
    parts.push(status);
  }
  if (contract.signed_at) {
    const signed = formatPaidDay(contract.signed_at);
    if (signed !== BLANK) {
      parts.push(signed);
    }
  }
  return parts.length ? parts.join(" · ") : BLANK;
}

export function pageRowCopy(count: number): string {
  const noun = count === 1 ? "row" : "rows";
  return `${count} ${noun} on this page. Newest paid date first.`;
}

export function uniquePartyIds(rows: readonly PublicPayment[]): string[] {
  const ids = new Set<string>();
  for (const row of rows) {
    ids.add(row.agency_id);
    if (row.beneficiary_id) {
      ids.add(row.beneficiary_id);
    }
  }
  return [...ids];
}
