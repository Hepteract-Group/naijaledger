/** List/record URL helpers for spec 0065. */

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function parseRowId(value: string | null | undefined): string | null {
  const trimmed = value?.trim() ?? "";
  return UUID_RE.test(trimmed) ? trimmed : null;
}

export function parseCompareIds(value: string | null | undefined): string[] {
  if (!value) {
    return [];
  }
  const seen = new Set<string>();
  const ids: string[] = [];
  for (const part of value.split(",")) {
    const id = parseRowId(part);
    if (!id || seen.has(id)) {
      continue;
    }
    seen.add(id);
    ids.push(id);
    if (ids.length === 2) {
      break;
    }
  }
  return ids;
}

function searchParams(search: string): URLSearchParams {
  const raw = search.startsWith("?") ? search.slice(1) : search;
  return new URLSearchParams(raw);
}

function hrefWithSearch(path: string, params: URLSearchParams): string {
  const query = params.toString();
  return query ? `${path}?${query}` : path;
}

export function listHrefWithRow(listPath: string, search: string, rowId: string): string {
  const params = searchParams(search);
  params.set("row", rowId);
  return hrefWithSearch(listPath, params);
}

export function recordHref(listPath: string, recordPath: string, search: string): string {
  void listPath;
  const params = searchParams(search);
  return hrefWithSearch(recordPath, params);
}

export function listHrefFromRecord(
  listPath: string,
  search: string,
  recordId: string,
  defaults: Record<string, string> = {},
): string {
  const params = searchParams(search);
  for (const [key, value] of Object.entries(defaults)) {
    if (!params.get(key)) {
      params.set(key, value);
    }
  }
  if (!parseRowId(params.get("row"))) {
    params.set("row", recordId);
  }
  return hrefWithSearch(listPath, params);
}

export function compareQueryValue(ids: readonly string[]): string | null {
  return ids.length ? ids.join(",") : null;
}
