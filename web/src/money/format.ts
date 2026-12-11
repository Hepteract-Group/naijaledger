/**
 * Public API money fields are integer minor units (kobo for NGN).
 * Display always converts to major currency units — never label raw kobo as NGN.
 * Source-agnostic: Ekiti / Anambra / Osun / OCP / any future loader.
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
  /**
   * `code` → "375,000,000 NGN" (Explore default).
   * `symbol` → "₦375,000,000" (Map / civic surfaces).
   */
  style?: "code" | "symbol";
  /** Override maximumFractionDigits (default 2). Map volumes often use 0. */
  maximumFractionDigits?: number;
};

function formatMajor(major: number, maximumFractionDigits: number): string {
  return major.toLocaleString(undefined, { maximumFractionDigits });
}

function formatBase(
  amountKobo: number,
  currency: string,
  style: "code" | "symbol",
  maximumFractionDigits: number,
): string {
  const major = formatMajor(koboToMajor(amountKobo), maximumFractionDigits);
  if (style === "symbol" && currency.toUpperCase() === "NGN") {
    return `₦${major}`;
  }
  return `${major} ${currency}`;
}

/**
 * Format API `value_amount` (kobo) for civic UI across Explore / Map / journey.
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
  const style = options?.style ?? "code";
  const maximumFractionDigits = options?.maximumFractionDigits ?? 2;
  const base = formatBase(amountKobo, currency, style, maximumFractionDigits);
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

/** Map / legend style: ₦… from live kobo sums (whole naira). */
export function formatNairaSymbolFromKobo(
  amountKobo: number | null | undefined,
  options?: { empty?: string; maximumFractionDigits?: number },
): string {
  return (
    formatMoneyFromKobo(amountKobo, "NGN", {
      style: "symbol",
      maximumFractionDigits: options?.maximumFractionDigits ?? 0,
      empty: options?.empty ?? "—",
    }) ??
    options?.empty ??
    "—"
  );
}
