import { useEffect, useMemo, useState } from "react";
import { fetchParty } from "../api/parties";
import { fetchPaymentFilterOptions, type PaymentFilterParty } from "../api/payments";
import { sortByDisplayLabel } from "../explore/sortOptions";

type PaymentPartyFilterProps = {
  role: "agency" | "beneficiary";
  label: string;
  allLabel: string;
  searchPlaceholder: string;
  selectedId: string;
  onSelect: (id: string | null) => void;
  /** Preloaded options from the shared filter-options fetch (agencies always full). */
  preload?: readonly PaymentFilterParty[];
};

export function PaymentPartyFilter({
  role,
  label,
  allLabel,
  searchPlaceholder,
  selectedId,
  onSelect,
  preload = [],
}: PaymentPartyFilterProps) {
  const [query, setQuery] = useState("");
  const [options, setOptions] = useState<PaymentFilterParty[]>([...preload]);
  const [selectedName, setSelectedName] = useState<string | null>(null);

  useEffect(() => {
    if (role === "agency") {
      setOptions([...preload]);
    }
  }, [role, preload]);

  useEffect(() => {
    if (!selectedId) {
      setSelectedName(null);
      return;
    }
    const fromOptions = options.find((party) => party.id === selectedId)?.name;
    if (fromOptions) {
      setSelectedName(fromOptions);
      return;
    }
    const fromPreload = preload.find((party) => party.id === selectedId)?.name;
    if (fromPreload) {
      setSelectedName(fromPreload);
      return;
    }
    let cancelled = false;
    void fetchParty(selectedId)
      .then((party) => {
        if (!cancelled) {
          setSelectedName(party.canonical_name.trim() || null);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setSelectedName(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId, options, preload]);

  useEffect(() => {
    if (role !== "beneficiary") {
      return;
    }
    let cancelled = false;
    const trimmed = query.trim();
    const handle = window.setTimeout(
      () => {
        void fetchPaymentFilterOptions({
          beneficiary_q: trimmed || undefined,
          beneficiary_limit: 2000,
        })
          .then((data) => {
            if (!cancelled) {
              setOptions(data.beneficiaries);
            }
          })
          .catch(() => {
            if (!cancelled) {
              setOptions([...preload]);
            }
          });
      },
      trimmed ? 200 : 0,
    );
    return () => {
      cancelled = true;
      window.clearTimeout(handle);
    };
  }, [role, query, preload]);

  const selectOptions = useMemo(() => {
    const base = role === "agency" ? preload : options;
    const merged = [...base];
    if (selectedId && !merged.some((party) => party.id === selectedId)) {
      const label = selectedName?.trim();
      if (label) {
        merged.push({ id: selectedId, name: label });
      }
    }
    return sortByDisplayLabel(merged, (party) => party.name);
  }, [role, preload, options, selectedId, selectedName]);

  return (
    <label className="explore-field payments-party-filter">
      <span>{label}</span>
      {role === "beneficiary" ? (
        <input
          type="search"
          value={query}
          placeholder={searchPlaceholder}
          aria-label={`${label} name search`}
          onChange={(event) => setQuery(event.target.value)}
        />
      ) : null}
      <select
        value={selectedId}
        aria-label={label}
        onChange={(event) => onSelect(event.target.value || null)}
      >
        <option value="">{allLabel}</option>
        {selectOptions.map((party) => (
          <option key={party.id} value={party.id}>
            {party.name}
          </option>
        ))}
      </select>
    </label>
  );
}
