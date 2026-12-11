/**
 * Public API money fields are integer minor units (kobo for NGN).
 * Display always converts to major currency units — never label raw kobo as NGN.
 */

export function koboToMajor(amountKobo: number): number {
  return amountKobo / 100;
}

export type FormatMoneyFromKoboOptions = {
  /** ISO date shown as "· as of YYYY-MM-DD" for archive honesty. */
  retrievedOn?: string | null;
  /**
   * When amount is null/undefined:
   * - omit (default) → return null
   * - string → return that placeholder (e.g. "—")
   */
  empty?: string;
};

function formatMajor(major: number): string {
  return major.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

/**
 * Format API `value_amount` (kobo) for civic UI.
 * Returns null when amount is missing unless `empty` is set.
 */
export function formatMoneyFromKobo(
  amountKobo: number | null | undefined,
  currency: string,
  options?: FormatMoneyFromKoboOptions,
): string | null {
  if (amountKobo == null) {
    return options?.empty ?? null;
  }
  const base = `${formatMajor(koboToMajor(amountKobo))} ${currency}`;
  const retrievedOn = options?.retrievedOn?.trim();
  if (retrievedOn) {
    return `${base} · as of ${retrievedOn}`;
  }
  return base;
}

/** Explore-style formatter: missing amounts render as an em dash. */
export function formatAmountFromKobo(
  amountKobo: number | null | undefined,
  currency: string,
  retrievedOn?: string | null,
): string {
  return formatMoneyFromKobo(amountKobo, currency, {
    retrievedOn,
    empty: "—",
  }) as string;
}
