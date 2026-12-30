# Licence / ToS note — FAAC monthly disbursement files

Issue: [#197 feat: ingest Federation Account Allocation Committee monthly disbursement PDFs](https://github.com/Hepteract-Group/naijaledger/issues/197)

This note belongs to that FAAC issue. No separate licence issue exists.

## OAGF — FAAC monthly disbursement reports

- **Publication URL**: https://oagf.gov.ng/publications/faac-report/
- **Homepage observed**: https://oagf.gov.ng/
- **Monthly PDF read**: https://oagf.gov.ng/wp-content/uploads/2026/08/Disbursement-June-2026.pdf
- **Publication pages observed**:
  - https://oagf.gov.ng/oagf_publications/disbursement-june-2026/
  - https://oagf.gov.ng/oagf_publications/disbursement-august-2026/
- **What was observed on 2026-12-30**:
  - Site footer on the FAAC catalog, homepage, June 2026 publication page, and August 2026 publication page: `Copyright 2022 | Office of the Accountant-General of the Federation`
  - Catalog page 1 listed monthly `Disbursement-*.pdf` files, including the June 2026 PDF above. No login.
  - The June 2026 PDF returned HTTP 200, `application/pdf`, `%PDF-1.7`, 36 pages. The text layer names `Office of the Accountant General of the Federation`. No copyright line, licence line, or reuse phrase was found in that text layer.
  - No terms-of-use, licence, privacy, disclaimer, or copyright page was found at `/terms/`, `/privacy/`, `/privacy-policy/`, `/disclaimer/`, or `/copyright/` (each returned HTTP 404).
  - robots.txt: `User-agent: *`, `Disallow: /wp-admin/`, `Allow: /wp-admin/admin-ajax.php`
- **Licence phrase as read**: none found
- **Date read**: 2026-12-30
- **Signed by**: human:founder-2026-12-30
- **Decision**: Wale decided on 2026-12-30 to use the public OAGF FAAC disbursement PDFs. This note does not invent a reuse licence. Fetch and archive the public OAGF FAAC catalog pages and same-origin Disbursement PDFs. Store citations with provenance. Do not write FAAC rows as `payments` or `budget_lines`. Human review is still required before any public claim.

## NBS — FAAC disbursement microdata

- **Publication URL**: https://microdata.nigerianstat.gov.ng/index.php/catalog/156
- **Homepage observed**: https://microdata.nigerianstat.gov.ng/index.php/home
- **Publisher homepage observed**: https://nigerianstat.gov.ng/
- **Terms pages read**:
  - https://nigerianstat.gov.ng/page/terms
  - https://microdata.nigerianstat.gov.ng/index.php/terms-of-use
  - https://nigerianstat.gov.ng/page/data-privacy-policy
- **What was observed on 2026-12-30**:
  - Catalog 156 title: `Nigeria - Federation Account Allocation Committee (FAAC) Disbursement`
  - Abstract as read: `The Federation Account Allocation Committee (FAAC) data is provided statutorily by the Office of the Accountant General of the Federation (OAGF), and reported by the National Bureau of Statistics.`
  - Catalog 156 listed public ZIP / PDF / XLSX downloads, including `July 2026 FAAC Disbursement Report`. No login was required to read the catalog page.
  - Catalog 156 HTML did not name an access category, and it did not link a terms or licence page. Metadata JSON for catalog 156 set each resource `rights` field to `null`.
  - Catalog and microdata homepage footer, after the page script filled the year: `© 2026,  National Bureau of Statistics | Microdata Catalog, All Rights Reserved.`
  - Publisher homepage footer: `Copyright © 2026.` then `National Bureau of Statistics.` and a `Terms of Use` link to https://nigerianstat.gov.ng/page/terms
  - NBS Terms & Conditions at https://nigerianstat.gov.ng/page/terms include: `The data and other materials provided by the National Bureau of Statistics will not be redistributed or sold to other individuals, institutions, or organizations with out the written agreement of the National Bureau of Statistics.`
  - The same Terms & Conditions page also says the data `will be used for statistical and scientific research purposes only` and that publications employing the data `will cite the source of data in accordance with the Citation Requirement provided with each dataset.`
  - The microdata Terms of Use page is World Bank Microdata Library boilerplate. It describes several access categories, including an Open Access summary. Catalog 156 did not say which category applies to FAAC.
  - The NBS privacy page describes microdata release categories and points public-use users at terms and conditions. That `terms and conditions` text on the privacy page was not a working link.
  - robots.txt on the microdata host returned HTTP 404.
- **Licence phrase as read**:
  - Catalog 156 page: none found
  - Catalog footer: `© 2026,  National Bureau of Statistics | Microdata Catalog, All Rights Reserved.`
  - NBS Terms & Conditions: `The data and other materials provided by the National Bureau of Statistics will not be redistributed or sold to other individuals, institutions, or organizations with out the written agreement of the National Bureau of Statistics.`
- **Date read**: 2026-12-30
- **Signed by**: human:founder-2026-12-30
- **Decision**: Wale decided on 2026-12-30 to leave catalog 156 off until NBS gives written agreement. Redistribution needs the written agreement quoted from https://nigerianstat.gov.ng/page/terms. No dedicated approval channel was published. Do not seed or fetch the NBS FAAC catalog until that written agreement exists.
