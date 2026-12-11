/** Sort dropdown option lists by display label (product: A–Z, sentinels stay outside). */

export function compareDisplayLabels(a: string, b: string): number {
  return a.localeCompare(b, "en", { sensitivity: "base" });
}

export function sortByDisplayLabel<T>(items: readonly T[], getLabel: (item: T) => string): T[] {
  return [...items].sort((left, right) => compareDisplayLabels(getLabel(left), getLabel(right)));
}
