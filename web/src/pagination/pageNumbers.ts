/** Page math for offset/limit list APIs that expose a filtered `total`. */

export function totalPages(total: number, pageSize: number): number {
  if (pageSize <= 0) {
    return 0;
  }
  if (total <= 0) {
    return 0;
  }
  return Math.ceil(total / pageSize);
}

export function currentPage(offset: number, pageSize: number): number {
  if (pageSize <= 0) {
    return 1;
  }
  return Math.floor(Math.max(0, offset) / pageSize) + 1;
}

export function offsetForPage(page: number, pageSize: number): number {
  const safePage = Math.max(1, Math.floor(page));
  return (safePage - 1) * Math.max(1, pageSize);
}

/**
 * Compact window of page numbers around the current page, always including 1 and last.
 * Returns null entries where a gap ("…") should render.
 */
export function visiblePageNumbers(page: number, pages: number, windowSize = 2): (number | null)[] {
  if (pages <= 0) {
    return [];
  }
  if (pages === 1) {
    return [1];
  }
  const clamped = Math.min(Math.max(1, page), pages);
  const marked = new Set<number>([1, pages]);
  for (let i = clamped - windowSize; i <= clamped + windowSize; i += 1) {
    if (i >= 1 && i <= pages) {
      marked.add(i);
    }
  }
  const sorted = [...marked].sort((a, b) => a - b);
  const out: (number | null)[] = [];
  let previous = 0;
  for (const value of sorted) {
    if (previous > 0 && value - previous > 1) {
      out.push(null);
    }
    out.push(value);
    previous = value;
  }
  return out;
}
