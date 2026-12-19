import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { fetchParty } from "../api/parties";
import {
  fetchPaymentFilterOptions,
  fetchPayments,
  type PaymentFilterParty,
  type PublicPayment,
} from "../api/payments";
import { ApiErrorBanner } from "../components/ApiErrorBanner";
import { DataModeBanner } from "../components/DataModeBanner";
import { NumberedPager } from "../components/NumberedPager";
import { PaymentPartyFilter } from "../components/PaymentPartyFilter";
import {
  BLANK,
  PAYMENTS_PAGE_SIZE,
  formatPaidDay,
  formatPaymentAmount,
  hasPaymentsFilters,
  pageRowCopy,
  parsePaymentsFilters,
  partyNameOrBlank,
  paymentSourceLabel,
  sourceFilterOptionsFromPrefixes,
  uniquePartyIds,
} from "../payments/helpers";
import { parseRowId } from "../record/listQuery";
import { openRecordFromList } from "../record/openRecord";
import { useListRowRestore } from "../record/useListRowRestore";

type ListState =
  | { kind: "loading" }
  | { kind: "error"; copy: ApiLoadErrorCopy }
  | { kind: "ok"; items: PublicPayment[]; total: number };

async function loadPartyNames(ids: readonly string[]): Promise<Record<string, string>> {
  const entries = await Promise.all(
    ids.map(async (id) => {
      try {
        const party = await fetchParty(id);
        const name = party.canonical_name.trim();
        return name ? ([id, name] as const) : null;
      } catch {
        return null;
      }
    }),
  );
  return Object.fromEntries(
    entries.filter((entry): entry is readonly [string, string] => entry != null),
  );
}

export function PaymentsPage() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const filters = parsePaymentsFilters(params);
  const restoreRow = parseRowId(params.get("row"));
  const [list, setList] = useState<ListState>({ kind: "loading" });
  const [names, setNames] = useState<Record<string, string>>({});
  const [agencies, setAgencies] = useState<PaymentFilterParty[]>([]);
  const [beneficiaries, setBeneficiaries] = useState<PaymentFilterParty[]>([]);
  const [sourcePrefixes, setSourcePrefixes] = useState<string[]>([]);

  const listQueryKey = `${filters.q}|${filters.agencyId}|${filters.beneficiaryId}|${filters.sourceRefPrefix}|${filters.offset}`;
  const filtersOn = hasPaymentsFilters(filters);

  const patchParams = (patch: Record<string, string | null>, resetOffset = false) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(patch)) {
      if (value == null || value === "") {
        next.delete(key);
      } else {
        next.set(key, value);
      }
    }
    if (resetOffset) {
      next.delete("offset");
    }
    setParams(next, { replace: true });
  };

  useEffect(() => {
    let cancelled = false;
    void fetchPaymentFilterOptions({ beneficiary_limit: 2000 })
      .then((data) => {
        if (cancelled) {
          return;
        }
        setAgencies(data.agencies);
        setBeneficiaries(data.beneficiaries);
        setSourcePrefixes(data.source_prefixes);
      })
      .catch(() => {
        /* filter chrome is optional; list still works */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    setList({ kind: "loading" });
    void fetchPayments({
      limit: PAYMENTS_PAGE_SIZE,
      offset: filters.offset,
      q: filters.q.trim() || undefined,
      agency_id: filters.agencyId || undefined,
      beneficiary_id: filters.beneficiaryId || undefined,
      source_ref_prefix: filters.sourceRefPrefix || undefined,
    })
      .then(async (page) => {
        if (cancelled) {
          return;
        }
        setList({ kind: "ok", items: page.items, total: page.total });
        const resolved = await loadPartyNames(uniquePartyIds(page.items));
        if (!cancelled) {
          setNames((current) => ({ ...current, ...resolved }));
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setList({ kind: "error", copy: describeApiLoadError(error) });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [
    listQueryKey,
    filters.offset,
    filters.q,
    filters.agencyId,
    filters.beneficiaryId,
    filters.sourceRefPrefix,
  ]);

  useListRowRestore(restoreRow, list.kind === "ok");

  const sourceOptions = useMemo(
    () => sourceFilterOptionsFromPrefixes(sourcePrefixes),
    [sourcePrefixes],
  );

  const openPayment = (id: string) => {
    openRecordFromList(navigate, "/payments", `/payments/${id}`, params.toString(), id);
  };

  const showLive = list.kind === "ok";
  const showEmptyArchive =
    list.kind === "ok" && list.items.length === 0 && !filtersOn && filters.offset === 0;
  const showFilteredEmpty =
    list.kind === "ok" && list.items.length === 0 && filtersOn && filters.offset === 0;
  const showTable = list.kind === "ok" && list.items.length > 0;
  const showPager = list.kind === "ok" && list.total > 0;

  return (
    <div className="page page--payments">
      <p className="page__kicker">Payments</p>
      <h1 className="page__title">Follow the payment</h1>
      <p className="page__lede">
        Public money that has already left an office. See who paid, who received it, and the
        archived record. Blank means this archive does not have that fact yet.
      </p>

      {showLive ? <DataModeBanner mode="live" message="Payments from the public archive." /> : null}

      <div className="explore-controls">
        <label className="explore-field explore-field--grow">
          <span>Purpose contains</span>
          <input
            type="search"
            value={filters.q}
            placeholder="Words from the purpose"
            onChange={(event) => patchParams({ q: event.target.value || null }, true)}
          />
        </label>
        <PaymentPartyFilter
          role="agency"
          label="Paid by"
          allLabel="All paying organisations"
          searchPlaceholder="Type a paying organisation"
          selectedId={filters.agencyId}
          preload={agencies}
          onSelect={(id) => patchParams({ agency_id: id }, true)}
        />
        <PaymentPartyFilter
          role="beneficiary"
          label="Paid to"
          allLabel="All recipients"
          searchPlaceholder="Type a recipient"
          selectedId={filters.beneficiaryId}
          preload={beneficiaries}
          onSelect={(id) => patchParams({ beneficiary_id: id }, true)}
        />
        <label className="explore-field">
          <span>Source</span>
          <select
            value={filters.sourceRefPrefix}
            aria-label="Source"
            onChange={(event) =>
              patchParams({ source_ref_prefix: event.target.value || null }, true)
            }
          >
            {sourceOptions.map((option) => (
              <option key={option.value || "all"} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      {list.kind === "loading" ? <p>Loading payments…</p> : null}
      {list.kind === "error" ? <ApiErrorBanner copy={list.copy} /> : null}

      {showEmptyArchive ? (
        <div className="payments-empty">
          <p>No payments are in this archive yet.</p>
          <p className="payments-empty__links">
            <Link to="/sources">Meet the sources</Link>
            <Link to="/explore">Follow a trail</Link>
          </p>
        </div>
      ) : null}

      {showFilteredEmpty ? (
        <p className="placeholder">
          No payments match these filters. Clear a filter or try fewer words from the purpose.
        </p>
      ) : null}

      {showTable || showPager ? (
        <div className="explore-main">
          {showTable ? (
            <div className="explore-table-wrap">
              <table className="explore-table">
                <thead>
                  <tr>
                    <th scope="col">Paid</th>
                    <th scope="col">Amount</th>
                    <th scope="col">Purpose</th>
                    <th scope="col">Paid by</th>
                    <th scope="col">Paid to</th>
                    <th scope="col">Source</th>
                  </tr>
                </thead>
                <tbody>
                  {list.items.map((row) => (
                    <tr
                      key={row.id}
                      data-record-row={row.id}
                      className={restoreRow === row.id ? "is-active" : undefined}
                      tabIndex={0}
                      onKeyDown={(event) => {
                        if (event.key === "Enter") {
                          openPayment(row.id);
                        }
                      }}
                    >
                      <td>{formatPaidDay(row.paid_at)}</td>
                      <td>{formatPaymentAmount(row.amount, row.currency)}</td>
                      <td>
                        <button
                          type="button"
                          className="linkish"
                          onClick={() => openPayment(row.id)}
                        >
                          {row.purpose?.trim() || BLANK}
                        </button>
                      </td>
                      <td>{partyNameOrBlank(row.agency_id, names)}</td>
                      <td>{partyNameOrBlank(row.beneficiary_id, names)}</td>
                      <td>{paymentSourceLabel(row.source_ref)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="placeholder">No payments on this page.</p>
          )}
          {showPager && list.kind === "ok" ? (
            <NumberedPager
              total={list.total}
              pageSize={PAYMENTS_PAGE_SIZE}
              offset={filters.offset}
              copy={pageRowCopy(list.items.length)}
              onOffsetChange={(nextOffset) =>
                patchParams({ offset: nextOffset === 0 ? null : String(nextOffset) })
              }
            />
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
