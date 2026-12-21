import { formatAmountFromKobo } from "../money/format";

export const BUDGET_LINES_PAGE_SIZE = 50;
export const BLANK = "—";

export const BUDGET_DOCUMENT_SLUGS = [
  "2024-appropriation-act",
  "2024-appropriation-bill",
  "2025-appropriation-act",
  "2025-appropriation-act-as-passed",
  "2026-appropriation-act-details-pdf",
  "2026-appropriation-bill-details",
] as const;

export type BudgetLinesListFilters = {
  q: string;
  year: string;
  agencyId: string;
  jurisdiction: string;
  document: string;
  sourceId: string;
  offset: number;
};

export function parseOffset(value: string | null): number {
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < 0) {
    return 0;
  }
  return parsed;
}

export function parseBudgetLinesFilters(params: URLSearchParams): BudgetLinesListFilters {
  return {
    q: params.get("q") ?? "",
    year: params.get("year")?.trim() ?? "",
    agencyId: params.get("agency_id")?.trim() ?? "",
    jurisdiction: params.get("jurisdiction")?.trim() ?? "",
    document: params.get("document")?.trim() ?? "",
    sourceId: params.get("source_id")?.trim() ?? "",
    offset: parseOffset(params.get("offset")),
  };
}

export function hasBudgetLinesFilters(filters: BudgetLinesListFilters): boolean {
  return Boolean(
    filters.q.trim() ||
    filters.year ||
    filters.agencyId ||
    filters.jurisdiction ||
    filters.document ||
    filters.sourceId,
  );
}

export function yearFilterValue(year: string): number | undefined {
  if (!year) {
    return undefined;
  }
  const parsed = Number(year);
  if (!Number.isInteger(parsed)) {
    return undefined;
  }
  return parsed;
}

export function formatBudgetAmount(amount: number | null | undefined, currency: string): string {
  return formatAmountFromKobo(amount, currency);
}

export function formatBudgetLineAmount(
  amount: number | null | undefined,
  currency: string,
  rowClass: string | null | undefined,
): string {
  const printed = formatBudgetAmount(amount, currency);
  if (rowClass === "parent") {
    return `${printed} (heading on the page)`;
  }
  if (rowClass === "total") {
    return `${printed} (printed total)`;
  }
  return printed;
}

export function officeNameOrBlank(name: string | null | undefined): string {
  const trimmed = name?.trim();
  return trimmed || BLANK;
}

export function textOrBlank(value: string | null | undefined): string {
  const trimmed = value?.trim();
  return trimmed || BLANK;
}

export function formatRecordedDay(value: string | null | undefined): string {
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

export function pageRowCopy(count: number): string {
  const noun = count === 1 ? "row" : "rows";
  return `${count} ${noun} on this page. Newest year, then office A–Z, then code.`;
}

export function documentFilterOptions(): { value: string; label: string }[] {
  const slugs = [...BUDGET_DOCUMENT_SLUGS].sort((left, right) =>
    left.localeCompare(right, "en", { sensitivity: "base" }),
  );
  return [
    { value: "", label: "All documents" },
    ...slugs.map((slug) => ({ value: slug, label: slug })),
  ];
}

export function yearFilterOptions(): { value: string; label: string }[] {
  return [
    { value: "", label: "All years" },
    { value: "2024", label: "2024" },
    { value: "2025", label: "2025" },
    { value: "2026", label: "2026" },
  ];
}

export function jurisdictionFilterOptions(): { value: string; label: string }[] {
  return [
    { value: "", label: "All jurisdictions" },
    { value: "federal", label: "federal" },
  ];
}

export function provenancePages(edges: readonly { page: number | null }[]): number[] {
  const pages: number[] = [];
  for (const edge of edges) {
    if (edge.page != null && !pages.includes(edge.page)) {
      pages.push(edge.page);
    }
  }
  return pages;
}

/** One strip model per edge so each archived page keeps its own document citation. */
export function provenanceByEdge<
  T extends {
    status: "present" | "missing";
    edge_count: number;
    documents: readonly { id: string }[];
    edges: readonly { id: string; document_id: string }[];
  },
>(provenance: T): T[] {
  if (provenance.status !== "present" || provenance.edges.length === 0) {
    return [provenance];
  }
  return provenance.edges.map((edge) => ({
    ...provenance,
    edge_count: 1,
    status: "present" as const,
    edges: [edge],
    documents: provenance.documents.filter((doc) => doc.id === edge.document_id),
  }));
}
