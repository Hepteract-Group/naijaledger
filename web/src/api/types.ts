export type Page<T> = {
  items: T[];
  limit: number;
  offset: number;
  /** Length of this page (items.length). */
  count: number;
  /** Filtered archive total for numbered pagination. */
  total: number;
};

export function buildQuery(params: Record<string, string | number | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") {
      continue;
    }
    search.set(key, String(value));
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}
