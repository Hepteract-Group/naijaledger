/** Known OCDS role codes → civic, title-case labels (founder: human values over codes). */
const ROLE_LABELS: Record<string, string> = {
  buyer: "Buyer",
  procuringentity: "Procuring entity",
  supplier: "Supplier",
  tenderer: "Tenderer",
  funder: "Funder",
  payer: "Payer",
  payee: "Payee",
  reviewbody: "Review body",
};

/**
 * Map a stored OCDS role code to a display label.
 * Unknown codes get a light title-case fallback — never invent missing roles.
 */
export function formatPartyRoleLabel(role: string): string {
  const key = role.trim().toLowerCase();
  if (!key) {
    return "";
  }
  const known = ROLE_LABELS[key];
  if (known) {
    return known;
  }
  // procuringEntity / procuring_entity → "Procuring entity"
  const spaced = key.replace(/[_-]+/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2");
  return spaced.replace(/\b\w/g, (ch) => ch.toUpperCase());
}

/** Deduped display labels for party roles; empty input → empty list. */
export function formatPartyRoleLabels(roles: string[] | null | undefined): string[] {
  if (!roles?.length) {
    return [];
  }
  const labels: string[] = [];
  const seen = new Set<string>();
  for (const role of roles) {
    const label = formatPartyRoleLabel(role);
    if (!label || seen.has(label)) {
      continue;
    }
    seen.add(label);
    labels.push(label);
  }
  return labels;
}
