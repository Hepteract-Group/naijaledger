import type { NavigateFunction } from "react-router-dom";
import { listHrefWithRow, recordHref } from "./listQuery";

/** Replace the list entry with `row`, then push the record path with the same query. */
export function openRecordFromList(
  navigate: NavigateFunction,
  listPath: string,
  recordPath: string,
  search: string,
  rowId: string,
): void {
  const withRow = listHrefWithRow(listPath, search, rowId);
  const queryIndex = withRow.indexOf("?");
  const nextSearch = queryIndex >= 0 ? withRow.slice(queryIndex) : "";
  navigate(withRow, { replace: true });
  navigate(recordHref(listPath, recordPath, nextSearch));
}
