import { useEffect, useState } from "react";
import { fetchParties, fetchParty } from "../api/parties";
import { sortByDisplayLabel } from "../explore/sortOptions";

type PartyNameFilterProps = {
  label: string;
  allLabel: string;
  searchPlaceholder: string;
  selectedId: string;
  onSelect: (id: string | null) => void;
};

export function PartyNameFilter({
  label,
  allLabel,
  searchPlaceholder,
  selectedId,
  onSelect,
}: PartyNameFilterProps) {
  const [query, setQuery] = useState("");
  const [options, setOptions] = useState<{ id: string; name: string }[]>([]);
  const [selectedName, setSelectedName] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedId) {
      setSelectedName(null);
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
  }, [selectedId]);

  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setOptions([]);
      return;
    }
    let cancelled = false;
    const handle = window.setTimeout(() => {
      void fetchParties({ q: trimmed, limit: 50 })
        .then((page) => {
          if (cancelled) {
            return;
          }
          const named = page.items
            .map((party) => ({ id: party.id, name: party.canonical_name.trim() }))
            .filter((party) => party.name);
          setOptions(sortByDisplayLabel(named, (party) => party.name));
        })
        .catch(() => {
          if (!cancelled) {
            setOptions([]);
          }
        });
    }, 200);
    return () => {
      cancelled = true;
      window.clearTimeout(handle);
    };
  }, [query]);

  const selectOptions = (() => {
    const merged = [...options];
    if (selectedId && !merged.some((option) => option.id === selectedId)) {
      merged.push({
        id: selectedId,
        name: selectedName || "Selected organisation",
      });
    }
    return sortByDisplayLabel(merged, (party) => party.name);
  })();

  return (
    <label className="explore-field payments-party-filter">
      <span>{label}</span>
      <input
        type="search"
        value={query}
        placeholder={searchPlaceholder}
        aria-label={`${label} name search`}
        onChange={(event) => setQuery(event.target.value)}
      />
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
