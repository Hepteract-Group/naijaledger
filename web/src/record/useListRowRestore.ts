import { useEffect } from "react";

export function useListRowRestore(rowId: string | null, ready: boolean): void {
  useEffect(() => {
    if (!ready || !rowId) {
      return;
    }
    const escaped = typeof CSS !== "undefined" && CSS.escape ? CSS.escape(rowId) : rowId;
    const el = document.querySelector(`[data-record-row="${escaped}"]`);
    if (!(el instanceof HTMLElement) || typeof el.scrollIntoView !== "function") {
      return;
    }
    const reduceMotion =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "nearest" });
  }, [rowId, ready]);
}
