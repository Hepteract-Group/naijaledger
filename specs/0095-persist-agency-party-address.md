# Spec 0095 — Persist agency `parties.address` from Ekiti OCDS packages

- **Epic / Issue**: v0.1b / [#237 Persist agency parties.address from Ekiti OCDS packages (no public DTO change)](https://github.com/Hepteract-Group/naijaledger/issues/237). DS3.
- **Status**: In review
- **Author**: agent
- **Needs human decision?**: no — public `address` stays omitted until #232. Empty `{}` is absent. This spec does not choose a public-display option.

This spec PR writes the contract only. It does not implement the loader, change `catalog.py`, enable a source, sign a licence, write live Memgraph, or touch `naijaledger_demo`.

Spec [0089](0089-state-ocds-openapi-packages.md) names the OpenAPI package fetch and the package types. This spec reuses `StateOcdsPackage` / `StateOcdsRelease` / `StateOcdsParty.address`. It does not re-specify fetch, list mapping, or contract creation. Spec [0023](0023-public-read-api.md) is the public party contract. Spec [0011](0011-canonical-finance-schema.md) already has `parties.address jsonb`. Spec [0012](0012-ocds-normalizer.md) already maps a party address dict onto `NormalizedParty.address`.

Inventory base: `origin/main` at `d3cc07320063561748dc1b8e34a0363bc1a72e62`.

## 1. Problem

Ekiti HTML load (spec 0032) cannot store party `address`. The same host publishes Open Contracting Data Standard (OCDS) packages whose agency parties sometimes carry a street address. Observed Bureau of Public Procurement (BPP) object, processes `4081` / `3133` / `3107` / `1150` (spec 0089 §3.5):

```json
{
  "streetAddress": "Government House,\r\nOke-Bareke,\r\nAdo-Ekiti,",
  "locality": "Ado-Ekiti ",
  "region": "Ekiti State",
  "countryName": "Nigeria"
}
```

The issue records demo `parties.address` fill as 0/69. That figure is historical context. This spec PR does not query `naijaledger_demo`.

On current `main` the OCDS path is only half-ready for this ticket:

- `normalize_ocds_release` copies `party.address` whenever the value is a `dict`, including empty `{}`.
- `load_normalized_release` writes that dict with `COALESCE(incoming, stored)`. An incoming `{}` is not SQL null, so it would store `{}` and would replace a real stored address.
- Agency role fold is `buyer` and `procuringentity` only. Live packages print `Procuring entity`. Without the spec 0089 fold, that party is typed `company`, and an agency-only persist would miss it.

Public `GET /v1/parties` and `GET /v1/parties/{id}` already omit `address`. `PublicParty` has no `address` field. List SQL `_PARTY_PUBLIC_COLUMNS` does not select `address`. Journey party summaries omit `address`. Partner export reuses the same public DTOs (spec 0025). That omit stays.

#237 stores the lawful package address on the agency row and keeps the public omit. Public display waits on #232.

Derives from `docs/architecture/SYSTEM_DESIGN.md` §4.5–4.7, `docs/architecture/data-model.md` (`parties.address`), and `.cursor/rules/provenance-and-verification.mdc`.

## 2. Scope & non-scope

- **In scope** (the later implementation PR that satisfies this spec)
  - Read `StateOcdsPackage.releases[].parties[]` from packages the #235 / spec 0089 path already fetched and archived.
  - Walk every release. Collect agency addresses from all of them. Do not read only the last release.
  - Type agency parties with the spec 0089 §3.5 role fold: `buyer`, `procuringentity`, `procuring entity`, `payer`, `review body` after casefold.
  - Persist `parties.address` for those agency parties only when the address is nonempty.
  - Treat empty `{}` as absent. Do not store `{}`. Do not erase a stored address with `{}` or null.
  - Keep public `/v1/parties` and `/v1/parties/{id}` omitting `address`. Keep journey party summaries and partner export on the same public DTO omit.
  - Fixture tests. No live network in unit tests. Isolated test database only.
- **Out of scope**
  - This spec PR: no loader, no catalog change, no source enable, no licence file, no live fetch job, no Memgraph write, no `naijaledger_demo`.
  - Re-specifying `GET /openapi/Procurements`, `GET /openapi/PackagesApi/{id}`, list mapping, supplier fill, award-id rewrite, or contract creation (spec 0089 / #235).
  - Public DTO, OpenAPI, or UI change that adds `address` or `identifiers` (#232).
  - Corporate Affairs Commission (CAC) enrichment, geocoding, or inventing an address.
  - Requiring persist of company or person package addresses. If a later #235 implementation already stores a nonempty company address through the shared OCDS path, that is allowed. This ticket’s required write is agency. Empty `{}` stays absent for every party type the OCDS loader writes.
  - Persisting `contactPoint` emails (spec 0089 §4.3).
  - HTML listing address cells, award `place_address`, or tender `meta.address`.
  - Graph projection of `parties.address`. Live Memgraph rebuild is not part of this ticket.
  - Enabling a second state host.

## 3. Design

```text
StateOcdsPackage                          # spec 0089; already archived by #235
  → walk every StateOcdsRelease
  → for each StateOcdsParty:
        fold roles (0089 §3.5)
        if party_type is agency:
              address = nonempty_party_address(party.address)
              write parties.address only when address is a nonempty dict
  → public /v1/parties still omits address
```

Implementation may run inside the #235 load, or as a follow-up write on the same archived package. It must not invent a second package type, a second fetch, or a second party identity scheme. Get-or-create stays `(party_type, lower(canonical_name))`. Do not fuzzy-merge.

If the list row created the process agency from `ProcuringEntityName` / `MDA` and the package agency party uses a different canonical name, do not merge those rows. Persist the nonempty address on the stored party that matches the package party’s type and canonical name. At least one agency row from a package-backed load must then hold that address.

`Payee` on this host is the contractor. Type it `company` unless a supplier role is also present (spec 0089 §3.5). Do not treat a Payee address as an agency address.

### 3.1 Nonempty rule

Reuse spec 0089 `nonempty_party_address(address: object) -> dict | None`.

Return a dict only when all of these hold:

1. `address` is a `dict`.
2. At least one value is a string that is nonempty after strip.
3. Empty `{}` returns `None`.
4. A dict whose string fields are all missing, null, or whitespace-only returns `None`.
5. A non-dict (`null`, `""`, a list, a bare string) returns `None`.

Observed keys: `streetAddress`, `locality`, `region`, `countryName`. Also accept standard OCDS `postalCode` / `country` if a later package includes them. Do not invent missing keys. Do not rewrite publisher strings. Do not geocode.

When the helper returns `None`, `NormalizedParty.address` is `None`. The loader then leaves the stored `parties.address` unchanged.

### 3.2 Current-code gaps the implementation must close

| Current `main` behaviour | Required behaviour |
| --- | --- |
| Any address `dict`, including `{}`, is copied onto `NormalizedParty` | Copy only a nonempty dict |
| Upsert writes incoming `{}` and can replace a stored address | Incoming absent / `{}` never writes `{}` and never erases |
| `"Procuring entity"` is not an agency role | Fold as spec 0089 §3.5 so the BPP party is `agency` |
| Last-release-only read would miss parties on earlier releases | Walk every release |

The public omit on current `main` already holds. Implementation must keep it. Add or keep a regression that seeds a stored `parties.address` and asserts `"address" not in` the `/v1/parties` list item and detail body.

### 3.3 Public contract (unchanged)

Current `PublicParty` fields on `main`: `id`, `party_type`, `canonical_name`, `aliases`, `roles`, `merged_into_id`, `portal_class`, `portal_asset_range`, `portal_employee_count`, `created_at`, `updated_at`.

`address` is not in that list. `identifiers` and raw `meta` stay omitted. This ticket does not add fields.

`GET /v1/parties/{id}/provenance` stays a provenance document. It does not grow an `address` field.

### 3.4 Provenance

A stored address is part of the party row. The party already needs a `provenance_edge` to the archived package document and extraction (spec 0013 / spec 0089). Do not store an address that has no package source. Do not invent page/region boxes the JSON path does not have.

### 3.5 Tests and databases

Later implementation tests use fixture packages. They use an isolated pytest database. They do not use the shared Mac test database. They do not query or write `naijaledger_demo`. They do not open live Memgraph at `bolt://localhost:7687`.

## 4. Data contracts / schemas

### 4.1 Reused package types (spec 0089 §4.2–4.3)

Do not invent a second package type.

`StateOcdsPackage.releases` is a list of `StateOcdsRelease`. Each release may carry `parties`: a list of `StateOcdsParty`.

`StateOcdsParty.address` is a dict or `{}`. Persist only when nonempty.

#237 reads those party objects, writes agency `parties.address`, and must not add `address` to public `/v1/parties`.

### 4.2 Stored column

`parties.address` remains `jsonb null` (spec 0011). A stored nonempty value is the publisher object, for example:

```json
{
  "streetAddress": "Government House,\r\nOke-Bareke,\r\nAdo-Ekiti,",
  "locality": "Ado-Ekiti ",
  "region": "Ekiti State",
  "countryName": "Nigeria"
}
```

SQL null means unknown. `{}` is not a stored value after this ticket.

### 4.3 Functions (implementation)

```python
def nonempty_party_address(address: object) -> dict | None: ...

def agency_party_address_from_package(
    package: StateOcdsPackage,
) -> list[tuple[str, dict]]:
    """(canonical_name, nonempty address) for agency parties across every release."""
```

If spec 0089 implementation already lands `nonempty_party_address`, this ticket reuses that function. It does not add a second helper with a different empty rule.

Load summary may count `addresses_written`, matching spec 0089 §4.5. That count is optional. It is not a new metrics service.

### 4.4 Public JSON (must stay omitted)

```json
{
  "id": "…",
  "party_type": "agency",
  "canonical_name": "Ekiti State Bureau of Public Procurement",
  "aliases": [],
  "roles": ["buyer", "procuringentity"],
  "merged_into_id": null,
  "portal_class": null,
  "portal_asset_range": null,
  "portal_employee_count": null,
  "created_at": "…",
  "updated_at": "…"
}
```

The body above must not gain `address` or `identifiers`.

## 5. Acceptance criteria (testable)

These apply to the later implementation PR, not this spec PR.

- [ ] A fixture `StateOcdsPackage` whose first release has an agency `StateOcdsParty` with the BPP-style nonempty `address`, and whose last release has `parties: []`, stores that address on `parties.address` for the agency row. A last-release-only walker fails this test.
- [ ] The same fixture types a party whose role is `Procuring entity` as `agency`.
- [ ] `nonempty_party_address({})` returns `None`. Loading a party whose address is `{}` leaves `parties.address` SQL null. The stored value is not `{}`.
- [ ] A party whose address strings are only whitespace does not write `parties.address`.
- [ ] Reload with `{}` or a missing address does not erase a previously stored nonempty address.
- [ ] A later nonempty address for the same agency party may replace the stored address.
- [ ] At least one agency party loaded from a package fixture has a nonempty `parties.address` in Postgres.
- [ ] `GET /v1/parties` and `GET /v1/parties/{id}` JSON omit `address` even when the stored row has a nonempty address. The same bodies omit `identifiers`.
- [ ] Journey agency summary still omits `address`.
- [ ] Partner `/v1/export/parties` reuses `PublicParty` and still omits `address`.
- [ ] No address is invented when the package party has no address object.
- [ ] `Payee` address is not stored as an agency address.
- [ ] Implementation tests use fixture JSON, make no live portal call, do not open live Memgraph `bolt://localhost:7687`, and do not use `naijaledger_demo`.
- [ ] This spec PR contains only `specs/0095-persist-agency-party-address.md`. It does not edit `specs/README.md`.

## 6. Risks & mitigations

| Risk | Mitigation |
| --- | --- |
| Accidental public leak of stored address | Keep `PublicParty` omit. Regression on list, detail, journey summary, and partner export. |
| Empty `{}` stored or wiping a real address | `nonempty_party_address`; incoming absent never erases. |
| `"Procuring entity"` typed as company, so agency persist misses BPP | Reuse spec 0089 role fold. |
| Last-release-only read drops the address | Walk every release; fixture with an empty last `parties` list. |
| List agency name and package agency name differ | No fuzzy-merge. Persist on the package party’s stored row. |
| Company address mistaken for the ticket’s required write | Required persist is agency. Payee is not agency. |
| Implementation starts before #235 package load exists | This spec reuses 0089 types. Later code waits on that load path. |
| Tests wipe demo or shared local data | Isolated pytest database. No `naijaledger_demo`. No live Memgraph. |

## 7. Open questions

None blocking.

Settled:

- Public address display stays #232.
- Empty `{}` is absent.
- Persist address only when nonempty.
- Reuse `StateOcdsPackage` / `StateOcdsRelease` / `StateOcdsParty.address` from spec 0089.
- Public `/v1/parties` still omits `address`.
- This PR is the spec only. Implementation stays parked until a later delivery pick.
