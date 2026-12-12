# Spec 0054 — Crowdsourced site evidence MVP (place pin + photos + agent mod + K=3)

- **Epic / Issues**: #274 / #275 #276 #277 #278 #279
- **Status**: Approved
- **Author**: product-manager agent
- **Needs human decision?**: no — product Qs locked 2026-12-11; Tracka email optional (WhatsApp already sent)
- **Numbering**: Was briefly 0045 (Lagos) then 0047 (Kogi collision on main). Canonical id is **0054**.

## 1. Problem

Awards show money and parties but not ground delivery. Citizens need to attach **photos** to a **pinned place**; agents triage; after **3 distinct devices** we show soft “community sightings” — never “verified complete.” Plan: Project `docs/crowdsource-site-verification-plan.md`.

## 2. Scope & non-scope

- **In scope**
  - Place pin on awards: `place_lat`, `place_lng`, `place_address`, `place_confidence` (`manual`|`geocoded`|`unknown`)
  - `site_evidence` quarantine/public rows: photo-only, anonymous `device_hash`, EXIF/GPS snapshot, moderation status
  - Upload API (multipart) → WORM document + quarantine
  - Agent moderation checklist (strict) + escalate reason codes
  - Soft sightings list + K=3 badge on award
  - Fixture/synthetic media for eng demo (#278) — no field volunteers
- **Out of scope**
  - Video; user accounts; Tracka dependency; auto “completed/fraud”; inventing pins or names

## 3. Design

```text
Award (+ place pin)
  → POST /v1/site-evidence (photo + device_hash + optional caption)
  → archive bytes → site_evidence status=submitted
  → agent checklist → reject | hold_escalate | recommend_publish
  → publish_sighting (neutral) → public list
  → when ≥3 distinct device_hash published near pin → soft badge
```

### 3.1 Place pin (#279)

| Column | Type | Notes |
| --- | --- | --- |
| place_lat | NUMERIC | WGS84; nullable |
| place_lng | NUMERIC | nullable |
| place_address | TEXT | nullable |
| place_confidence | TEXT | `manual` \| `geocoded` \| `unknown`; default `unknown` |

Never invent coordinates. Blank OK. GPS check uses haversine; default radius **R = 300 m** (config).

### 3.2 site_evidence (#275)

| Column | Notes |
| --- | --- |
| id | UUID |
| award_id | FK awards |
| document_id | FK documents (archived photo) |
| device_hash | TEXT; anonymous independence key |
| caption | TEXT nullable; ≤280 |
| capture_lat/lng | from EXIF/client; nullable |
| capture_at | timestamptz nullable |
| exif_stripped | bool |
| status | `submitted` \| `rejected` \| `hold_escalate` \| `published_sighting` |
| mod_reason | TEXT nullable |
| moderated_at | timestamptz nullable |
| meta | jsonb |

### 3.3 Agent moderation (#276)

Checks per plan §4: pin present, GPS within R (or escalate if missing), EXIF note, reject clear minors/faces policy, spam/dup perceptual hash, caption not defamatory, device_hash present. Strong claims → `hold_escalate` for Wale. Soft sighting publish = neutral photos only.

### 3.4 Soft badge (#277)

`corroborated_sightings: true` when count(distinct device_hash) among `published_sighting` for award ≥ **3**. Public copy: “Community sightings” / “3 community sightings” — **not** “verified complete.”

## 4. Acceptance criteria

- [ ] Migration adds award place columns + `site_evidence` table
- [ ] Public award/journey exposes place fields (nulls honest)
- [ ] Ops/admin or seed can set manual pin without inventing
- [ ] Upload stores photo in archive + quarantine row; not public by default
- [ ] Agent checklist function returns structured pass/fail/escalate (unit-tested with fixtures)
- [ ] Published list endpoint returns only `published_sighting`
- [ ] K=3 badge computed correctly; same device does not inflate
- [ ] Fixture demo path (#278) loads synthetic photos without live volunteers
- [ ] No Tracka network dependency

## 5. Risks

| Risk | Mitigation |
| --- | --- |
| Child faces | Reject criteria; no auto face-ML required in MVP |
| Overclaim | Soft copy only |
| Missing pin | Upload hold `no_place_pin` |

## 6. Open questions

None blocking. Radius R default 300 m.
