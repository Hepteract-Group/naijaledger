import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { isApiFailure } from "../api/client";
import { fetchContract, type PublicContract } from "../api/contracts";
import { describeApiLoadError, type ApiLoadErrorCopy } from "../api/failureMessage";
import { fetchParty } from "../api/parties";
import {
  fetchPayment,
  fetchPaymentFilterOptions,
  fetchPayments,
  type PaymentFilterParty,
  type PublicPayment,
} from "../api/payments";
import { ApiErrorBanner } from "../components/ApiErrorBanner";
import { CitedSource } from "../components/CitedSource";
import { DataModeBanner } from "../components/DataModeBanner";
import { NumberedPager } from "../components/NumberedPager";
import { PaymentPartyFilter } from "../components/PaymentPartyFilter";
import { SubjectProvenanceStrip } from "../components/SubjectProvenanceStrip";
import {
  BLANK,
  PAYMENTS_PAGE_SIZE,
  contractSlot,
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

type ListState =
  | { kind: "loading" }
  | { kind: "error"; copy: ApiLoadErrorCopy }
  | { kind: "ok"; items: PublicPayment[]; total: number };

type DetailState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "error"; copy: ApiLoadErrorCopy }
  | {
      kind: "ok";
      payment: PublicPayment;
      contract: PublicContract | null;
    };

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

function PaymentDetailPanel({
  detail,
  names,
  listHref,
}: {
  detail: DetailState;
  names: Readonly<Record<string, string>>;
  listHref: string;
}) {
  if (detail.kind === "idle") {
    return null;
  }
  if (detail.kind === "loading") {
    return <p>Loading payment…</p>;
  }
  if (detail.kind === "missing") {
    return (
      <section className="detail-panel" aria-label="This payment">
        <h2 className="detail-panel__title">This payment</h2>
        <p>This payment is not in the archive.</p>
        <Link to={listHref}>Back to payments</Link>
      </section>
    );
  }
  if (detail.kind === "error") {
    return <ApiErrorBanner copy={detail.copy} />;
  }

  return (
    <section className="detail-panel" aria-label="This payment">
      <h2 className="detail-panel__title">This payment</h2>
      <dl className="detail-panel__dl">
        <div>
          <dt>Purpose</dt>
          <dd>{detail.payment.purpose?.trim() || BLANK}</dd>
        </div>
        <div>
          <dt>Amount</dt>
          <dd>{formatPaymentAmount(detail.payment.amount, detail.payment.currency)}</dd>
        </div>
        <div>
          <dt>Paid</dt>
          <dd>{formatPaidDay(detail.payment.paid_at)}</dd>
        </div>
        <div>
          <dt>Paid by</dt>
          <dd>{partyNameOrBlank(detail.payment.agency_id, names)}</dd>
        </div>
        <div>
          <dt>Paid to</dt>
          <dd>{partyNameOrBlank(detail.payment.beneficiary_id, names)}</dd>
        </div>
        <div>
          <dt>Contract</dt>
          <dd>{contractSlot(detail.payment.contract_id, detail.contract)}</dd>
        </div>
        <div>
          <dt>Source reference</dt>
          <dd>{detail.payment.source_ref?.trim() || BLANK}</dd>
        </div>
        <div className="detail-panel__quiet">
          <dt>Recorded</dt>
          <dd>{formatPaidDay(detail.payment.created_at)}</dd>
        </div>
        <div className="detail-panel__quiet">
          <dt>Last updated</dt>
          <dd>{formatPaidDay(detail.payment.updated_at)}</dd>
        </div>
        <div className="detail-panel__provenance">
          <SubjectProvenanceStrip kind="payment" subjectId={detail.payment.id} />
        </div>
      </dl>
      <CitedSource
        citation={{
          id: "payments-sources",
          label: "Source registry",
          href: "/sources",
          kind: "registry",
          note: "Provenance catalog",
        }}
      />
    </section>
  );
}

export function PaymentsPage() {
  const { id: paymentId } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const filters = parsePaymentsFilters(params);
  const [list, setList] = useState<ListState>({ kind: "loading" });
  const [names, setNames] = useState<Record<string, string>>({});
  const [detail, setDetail] = useState<DetailState>({ kind: "idle" });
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

  useEffect(() => {
    if (!paymentId) {
      setDetail({ kind: "idle" });
      return;
    }
    let cancelled = false;
    setDetail({ kind: "loading" });
    void fetchPayment(paymentId)
      .then(async (payment) => {
        if (cancelled) {
          return;
        }
        const ids = uniquePartyIds([payment]);
        const [resolved, contract] = await Promise.all([
          loadPartyNames(ids),
          payment.contract_id
            ? fetchContract(payment.contract_id).catch(() => null)
            : Promise.resolve(null),
        ]);
        if (cancelled) {
          return;
        }
        setNames((current) => ({ ...current, ...resolved }));
        setDetail({ kind: "ok", payment, contract });
      })
      .catch((error: unknown) => {
        if (cancelled) {
          return;
        }
        if (isApiFailure(error) && (error.status === 404 || error.status === 422)) {
          setDetail({ kind: "missing" });
          return;
        }
        setDetail({ kind: "error", copy: describeApiLoadError(error) });
      });
    return () => {
      cancelled = true;
    };
  }, [paymentId]);

  const sourceOptions = useMemo(
    () => sourceFilterOptionsFromPrefixes(sourcePrefixes, filters.sourceRefPrefix),
    [sourcePrefixes, filters.sourceRefPrefix],
  );

  const openPayment = (id: string) => {
    const search = params.toString();
    navigate(search ? `/payments/${id}?${search}` : `/payments/${id}`);
  };

  const listHref = params.toString() ? `/payments?${params.toString()}` : "/payments";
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
        <div className="explore-grid">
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
                        className={paymentId === row.id ? "is-active" : undefined}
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

          <aside className="explore-side">
            <PaymentDetailPanel detail={detail} names={names} listHref={listHref} />
          </aside>
        </div>
      ) : null}

      {paymentId && !showTable && !showPager ? (
        <aside className="explore-side">
          <PaymentDetailPanel detail={detail} names={names} listHref={listHref} />
        </aside>
      ) : null}
    </div>
  );
}
