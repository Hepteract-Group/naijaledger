import { describe, expect, it } from "vitest";
import {
  compareQueryValue,
  listHrefFromRecord,
  listHrefWithRow,
  parseCompareIds,
  parseRowId,
  recordHref,
} from "./listQuery";

const idA = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa";
const idB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb";
const idC = "cccccccc-cccc-cccc-cccc-cccccccccccc";

describe("record list query helpers", () => {
  it("parses one UUID row id and rejects malformed values", () => {
    expect(parseRowId(idA)).toBe(idA);
    expect(parseRowId("not-a-uuid")).toBeNull();
    expect(parseRowId("")).toBeNull();
    expect(parseRowId(null)).toBeNull();
  });

  it("parses at most two unique compare ids", () => {
    expect(parseCompareIds(`${idA},${idB},${idC}`)).toEqual([idA, idB]);
    expect(parseCompareIds(`${idA},${idA},nope,${idB}`)).toEqual([idA, idB]);
    expect(parseCompareIds(null)).toEqual([]);
  });

  it("writes row onto the list query and copies it onto the record path", () => {
    const list = listHrefWithRow(
      "/explore",
      "resource=tenders&state=EK&offset=50&compare=" + `${idA},${idB}`,
      idC,
    );
    expect(list).toBe(
      `/explore?resource=tenders&state=EK&offset=50&compare=${idA}%2C${idB}&row=${idC}`,
    );
    expect(recordHref("/explore", `/explore/tenders/${idC}`, list.slice("/explore".length))).toBe(
      `/explore/tenders/${idC}?resource=tenders&state=EK&offset=50&compare=${idA}%2C${idB}&row=${idC}`,
    );
  });

  it("rebuilds Back from the record query and fills row from the path when absent", () => {
    expect(
      listHrefFromRecord(
        "/explore",
        `resource=tenders&state=EK&offset=50&compare=${idA},${idB}&row=${idC}`,
        idC,
        { resource: "tenders" },
      ),
    ).toBe(`/explore?resource=tenders&state=EK&offset=50&compare=${idA}%2C${idB}&row=${idC}`);
    expect(listHrefFromRecord("/payments", "", idA)).toBe(`/payments?row=${idA}`);
    expect(listHrefFromRecord("/explore", "", idA, { resource: "tenders" })).toBe(
      `/explore?resource=tenders&row=${idA}`,
    );
  });

  it("serialises compare ids for the list URL", () => {
    expect(compareQueryValue([idA, idB])).toBe(`${idA},${idB}`);
    expect(compareQueryValue([])).toBeNull();
  });
});
