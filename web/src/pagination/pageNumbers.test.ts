import { describe, expect, it } from "vitest";
import { currentPage, offsetForPage, totalPages, visiblePageNumbers } from "./pageNumbers";

describe("pageNumbers", () => {
  it("computes page count and current page from total/limit/offset", () => {
    expect(totalPages(0, 50)).toBe(0);
    expect(totalPages(50, 50)).toBe(1);
    expect(totalPages(51, 50)).toBe(2);
    expect(totalPages(467_830, 50)).toBe(9357);
    expect(currentPage(0, 50)).toBe(1);
    expect(currentPage(50, 50)).toBe(2);
    expect(offsetForPage(1, 50)).toBe(0);
    expect(offsetForPage(3, 50)).toBe(100);
  });

  it("builds a compact numbered window with gaps", () => {
    expect(visiblePageNumbers(1, 1)).toEqual([1]);
    expect(visiblePageNumbers(1, 5)).toEqual([1, 2, 3, null, 5]);
    expect(visiblePageNumbers(5, 10)).toEqual([1, null, 3, 4, 5, 6, 7, null, 10]);
  });
});
