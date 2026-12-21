# Spec 0056 — Recover printed appropriation amounts

- **Epic / Issue**: Budget Office appropriation load / #325
- **Status**: Draft
- **Author**: agent
- **Needs human decision?**: no
- **Later stored-amount defects**: `specs/0066-appropriation-stored-amount-fixes.md`

## 1. Problem

The appropriation mapper skips amount cells it cannot read as one figure. Many of those cells still hold amounts printed on the Act page. Issue #321 kept a repeated identical figure and skipped two different figures so a joined integer could not crash the load. That skip now drops printed amounts. Heading cells such as `ACT AMOUNT` are also skipped, which is correct only if no figure is invented.

Proof: Project store `docs/budget-amount-skips.md`.

## 2. Scope & non-scope

- **In scope**
  - Detect the column-header row when Docling puts the MDA title on row 0.
  - Store one printed figure, including a figure beside `AMOUNT`, `ACT`, `ONGOING`, `NEW`, or a trailing table bracket.
  - Store a repeated identical figure once.
  - Split two or more different printed figures into separate budget lines.
  - Pair split figures with codes only when the code cell holds the same number of codes.
  - Leave a heading with no amount unloaded. Do not invent a figure.
  - Leave a digit cell unreadable when the stored digits are not a confirmed printed figure.
  - Where a bill-details row prints an MDA name, store that printed name as the office. Do not store a number-column `0` or another number-column figure as the office. Do not invent an office when the row prints no organisation name.
  - Reload archived budget PDFs without deleting existing `budget_lines`. When a reloaded row corrects a number-column office, update that existing row.
- **Out of scope**
  - Wiping `naijaledger_demo`.
  - Guessing a split the page does not show.
  - Inventing an amount for a blank cell.
  - Correcting a stored digit string the page read does not confirm.

## 3. Design

Docling tables for the 2024 Act sample start with an MDA title row. The mapper searches the first rows for a header that names a code or line item and an amount column. Data rows start after that header. When the header is not row 0, the printed organisation name in the title row is the office for that table. The appropriation banner cell is not an office.

Amount parse:

1. Split the cell on whitespace.
2. Ignore heading and status words: `ACT`, `AMOUNT`, `APPROPRIATION`, `CODE`, `LINE`, `ITEM`, `TYPE`, `ONGOING`, `NEW`, and broken header fragments of those words.
3. Strip a trailing or leading table bracket from a figure token.
4. One remaining figure is that amount, in kobo.
5. Repeated identical figures are that one amount.
6. Different figures become separate lines, in cell order. The joined digit string is not stored.
7. If code tokens and figures have the same count, zip them. Otherwise each split line gets a synthetic code from agency, printed code, split index, description, and that figure, so the natural key does not collapse two amounts onto one code or across MDAs.
8. A cell with no figure and no digits is skipped as `amount_heading`.
9. A cell whose digits cannot be read as printed figures is skipped as `amount_unreadable`.

Do not split an unseparated digit run.

Office cells on the 2024 and 2026 appropriation bill details use `NO | CODE | MDA | PERSONNEL | ...`. Docling often places the printed MDA name in the CODE cell and the PERSONNEL figure, including `0`, in the MDA cell. If the MDA cell is a number-column value and the CODE cell prints an organisation name, store that printed name as the office. A line description is not an organisation name. If the CODE cell is the printed code followed by that name, store the printed code as the code. If the CODE cell is the organisation name and another cell starts with the printed code, store that printed code. If the row prints no organisation name, do not invent an office from the number cell.

On reload, if the same document page already has that line under the old joined code or under the organisation name used as the code, update that row's office and code. Do not insert a second row and leave the number-column office in place.

`method_version` becomes `budget-office-appropriation-2`.

## 4. Data contracts

`parse_budget_amount_figures(raw, unit_scale)` returns the printed figures in kobo, or a skip reason.

Skip reasons:

- `amount_heading` — heading or status cell with no amount
- `amount_unreadable` — digits present but not a confirmed figure, or leftover non-amount text
- `amount_out_of_range` — figure outside PostgreSQL `bigint`

`BudgetAmountSkip` is unchanged.

## 5. Acceptance criteria

- [ ] A header row after an MDA title row is used for code, description, and amount columns.
- [ ] The printed MDA in an Act title row is stored as the office for that table's lines.
- [ ] Two Act tables with the same economic code keep both amounts under their printed MDAs.
- [ ] `ACT AMOUNT` and `AMOUNT` invent no figure and skip as `amount_heading`.
- [ ] `ONGOING 330,800,332` stores `330,800,332` naira in kobo.
- [ ] `AMOUNT 23,733,096` stores that figure.
- [ ] `120,000,000]` stores `120,000,000`.
- [ ] `1,151,758,571 1,151,758,571` stores that one figure.
- [ ] `66,719,333 6,427,173` stores both figures as separate lines.
- [ ] Two codes and two figures are paired in order.
- [ ] `},114,245` stays skipped as `amount_unreadable`.
- [ ] A bill-details row whose MDA cell is `0` and whose code cell is `0513001001 NATIONAL SPORTS COMMISSION HQTRS` stores office `NATIONAL SPORTS COMMISSION HQTRS` and code `0513001001`.
- [ ] A bill-details row whose MDA cell is `0` and whose code cell is `FOREIGN SERVICE ACADEMY (FSA)` stores that printed MDA as the office.
- [ ] A number-column office is not kept when the row prints the MDA name.
- [ ] A row with no printed organisation name does not gain an invented office from the number cell.
- [ ] A numeric MDA cell does not take a multi-word line description as the office.
- [ ] Reloading a corrected office updates the existing row.
- [ ] A later readable row still loads after a heading skip.
- [ ] Lint, typecheck, and tests pass on an isolated database and Memgraph `bolt://127.0.0.1:17687`.

## 6. Risks

- A split line whose code count does not match the figure count is stored under a synthetic code. The printed amount is kept. The page code may already exist on another row.
- Reload upserts recovered amounts. It does not delete older rows.

## 7. Open questions

- None. Unconfirmed digit cells stay skipped.
