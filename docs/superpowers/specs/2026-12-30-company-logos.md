# Company logos

Status: ready for approval
Risk: high (new table)
Size: M, two slices

## Summary

Everyone who works with ARP sees the logo of a company in front of its name: in the lists and tables of companies and as the
heading of a company's page. A company without a logo shows its initials in a tile of the same size. The logos are small files in
a private repository, `arp-logos`. `arp db logos load <folder>` reads a clone of it into Postgres. ARP never fetches a logo from
the internet.

Prototype, approved by the owner on 2026-12-30: https://claude.ai/artifact/6sYZhcDM28tdGFMjh9hauV

## Why

Long lists of names are easier to scan with a mark in front of each name. The corporate environment has no way out to the internet
other than `git clone`, so the files come with a repository.

## Rules

- **Logos are trademarks.** No logo of a real company goes into this repository, `arp-demo-data`, `arp-dev` or `arp-demo-pack`,
  which are public. Tests draw their own pictures.
- **A wrong logo is worse than none.** A file is matched to a company only by an identifier, never by its name.
- **A name never waits for its logo**, and nothing moves when the logo arrives.

## The folder

```
arp-logos/
  logos.csv
  logos/<file>.webp
```

`logos.csv` is UTF-8 with the head `file,name,isin,lei,cik,wide,source_url,fetched_on`, one row per company and logo.

- `file`: a file name in `logos/`, only `a-z`, `0-9`, `-` and `_`, ending in `.webp`.
- `isin`, `lei`, `cik`: at least one is filled. Several values in one cell are separated by a space.
- `wide`: `true` when the logo itself, without the empty margin of its picture, is at least three times as wide as high, else
  `false`. The load takes the value as given and does not measure it.
- `source_url`: where the picture came from. `fetched_on`: the day, `YYYY-MM-DD`.
- A picture is WebP, 56 x 56 px, at most 20,000 bytes. The logo is centred in it on a transparent or white ground.

## Backend

**Table `company_logos`** (new Alembic revision after the head of `main`, with `SELECT arp_count_changes('company_logos')`; model in
`arp/db/postgres_models.py`): `company_id` uuid, primary key and foreign key to `companies.id` with `ON DELETE CASCADE`; `image`
bytea; `wide` boolean; `source_url` text; `fetched_on` date; all not null. `company_merge` finds the foreign key by itself: when two
companies are merged, the one that stays keeps its logo, or takes the other's when it has none.

**`arp db logos load <folder> [--dry-run]`**, code in `arp/domains/data_hub/logos.py`, offered through `data_hub/public.py`:

1. Reads and checks the whole folder first. On the first fault it prints `logos.csv line <n>: <reason>` to stderr, exits 1 and
   changes nothing. Line 1 is the head. The reasons, checked in this order: `no identifier`, `bad file name`,
   `<file> is missing`, `<file> is not WebP`, `<file> is larger than 20000 bytes`, `<file> is not 56 x 56 px`, `bad date`, `wide is not true or false`.
   Without `logos.csv` it prints `No logos.csv in <folder>`; with another head `logos.csv: wrong columns`.
2. Finds the company of each row by its active identifiers, first ISIN, then LEI, then CIK, compared as the
   registry stores them (`normalise_identifier`). The first scheme that finds a company
   decides. If its values name two companies, or if a second row finds a company that already has a row, the row is left out.
3. Makes the table equal to the folder in one transaction: new, changed, and removed when the folder no longer has the company, so
   that a wrong logo goes away with the next load.
4. Prints `<a> new, <b> changed, <c> unchanged, <d> removed, <e> without a company, <f> left out`. With `--dry-run` it prints the
   same line with `Dry run: ` in front and changes nothing.

**`POST /api/company-logos/query`** for every signed-in role, body `{"companies": ["<ref>", …]}`, 1 to 100 refs, else 422. A ref is
what the screens hold, looked up in this order: a registry id (of a merged company: the one that stayed), an older company key
(`UNIVERSE` alias), an ISIN without a prefix. The answer is
`{"logos": {"<ref>": {"image": "data:image/webp;base64,…", "wide": false}}}`, with the refs spelled as asked. A ref without a logo or
without a company is not in it. One call takes the same number of SQL statements for 1 and for 100 refs. The route gets its entry in
`backend/tests/perf/budgets.json` (class `interactive`, a body with 100 refs), and `perf_seed.py` gives every company a drawn logo.

Images travel inside the answer because the API signs in by a header, which an `<img>` address cannot send.

## Frontend

**`CompanyLogo`** in `frontend/src/components/ui/CompanyLogo.tsx`, props `company` (the ref, or nothing), `name`, `size` (`"row"` default, `"page"`).
It stands with the written name and is hidden from screen readers.

- A square tile, 20 px with 4 px corners in a row, 28 px with 6 px corners in a heading, white ground under a logo in both themes,
  1px `--arp-line` edge. The tile has its size from the first paint.
- While the logo is being asked for, the tile is empty. Then it shows the logo or the initials. It shows the initials at once
  when there is no ref, and when the request fails.
- A `wide` logo cannot be read at 20 px: a row shows the initials, a heading the logo.
- Initials: the first letters of the first two words that are not a legal form or filler, in capitals. Left out, in any case
  and without their dots: `the of and & ag se sa n nv plc inc corp co com ltd limited group holding holdings company corporation
  class a b h`. When nothing is left, the first letter of the name.
- Refs are asked for when their tile is on the screen or less than 200 px from it, collected for one moment and sent together, at
  most 100 a request. An answer, also "no logo", stays for as long as the app is open: no ref is asked for twice. The refs of
  a failed request keep their initials until they come into view again; only then are they asked for again.
- The name stays the link or button it is today; the logo is not part of its text. Search, sorting and file exports do not change.

`Avatar` stays for people. `CompanyProfile.tsx` takes `CompanyLogo` in its place.

`DESIGN.md`, "People and attachments", gets the rule: a company has a square tile with its logo or initials, a person a round one.

### Where it stands

The two tables below are the complete list. They follow one thought: the name cell of a table of companies, and the heading of a page
about one. Running sentences, menus, search suggestions, charts, tooltips, file exports, titles of side panels, and tables where the
company is a line under another name stay without.

Slice 1, with the backend:

| Screen | Place |
| --- | --- |
| Data Hub, Companies (`#/companies`) | name cell of each row |
| Company page (`CompanyPage.tsx`), all tabs, and a contact of it (`ContactPage.tsx`) | `h1`, size `page` |
| Portfolio Analytics, Holdings (`HoldingsView.tsx`) | name cell; `FigureTable` gets an optional `logoOf(row)` for it. A position without a company, such as cash, shows no tile; its name keeps the same left edge |
| Company page, Relations (`LedgerSections.tsx`) | company cell |

Slice 2:

| Screen | Place |
| --- | --- |
| Portfolio Analytics, widgets that list companies (`WidgetBoard.tsx`) | name cell, as in Holdings |
| Security Master, all companies (`AllCompanies.tsx`) | name cell |
| Benchmarks, compare (`CompareStep.tsx`) | company cell |
| Argus run results (`ArgusRunPage.tsx`) | row head, also of waiting companies |
| Argus project results (`ArgusProjectResults.tsx`), `SectorView.tsx`, `PriorYear.tsx`, `ThemesResults.tsx`, `WaitingTheme.tsx` | row head |
| `CompanyValues.tsx`, `ThemeCompanyPage.tsx` | the company's name at the top, size `row` |
| Theme Lab, risks by company (`rd_lab/risks/Companies.tsx`) | name cell |
| StewardIQ, engagement companies (`desk/CompanyTable.tsx`) | name cell |
| StewardIQ, company profile (`desk/CompanyProfile.tsx`) | in place of the avatar, size `page`. The name is the title of the panel above it, so this is the one tile not directly in front of a name |
| Voting Analytics, company (`voting/CompanyBar.tsx`, `CompanyHead`) | `h2`, size `page`, by ISIN |
| Ask answers by company (`desk/AnswerTable.tsx`) | company cell |

## Not part of this

- Research & Ballot: it is being redesigned in PR 1377 and follows in its own change.
- Tables whose rows carry a company's name but no id (corrections, what-if, loading of filings, the stewardship ledger).
- Fetching logos in ARP, uploading one by hand, logos of funds, issuers of bonds or persons.
- The content of `arp-logos` and how its files are found and checked.

## Acceptance

"The folder F" in the rows below is written by the test: `logos.csv` and drawn 56 x 56 WebP pictures for company A (by ISIN), B (by
CIK, written with leading zeros, `wide` true), and a row whose ISIN no company has. A, B and C are companies in ARP; C has no row in F. A is
"Alpha Energy AG", B is "Beta Holdings Inc", C is "The Gamma Group plc". All three are in a portfolio and in the company list.
"Loaded" means `arp db logos load F` has run.

| ID   | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | F, no logo stored | `arp db logos load F` | exit 0, last line `2 new, 0 changed, 0 unchanged, 0 removed, 1 without a company, 0 left out` | holdout |
| AC-2 | Loaded | the same load again | `0 new, 0 changed, 2 unchanged, 0 removed, 1 without a company, 0 left out` | holdout |
| AC-3 | Loaded, then the picture of A replaced and the row of B deleted in F | load | `0 new, 1 changed, 0 unchanged, 1 removed, 1 without a company, 0 left out` | holdout |
| AC-4 | F, no logo stored | load with `--dry-run` | the line of AC-1 with `Dry run: ` in front, exit 0 | holdout |
| AC-5 | As AC-4 | afterwards `POST /api/company-logos/query` for A | `{"logos": {}}` | holdout |
| AC-6 | Loaded; then the second data row of F has a `file` that is not in `logos/`, and the picture of A is replaced | load | exit 1 and `logos.csv line 3: <file> is missing` on stderr | holdout |
| AC-7 | As AC-6 | afterwards the query for A | the picture of A from before | holdout |
| AC-8 | F with one data row that has the fault: no isin, lei and cik; `file` `../a.webp`; a PNG named `a.webp`; a WebP of 20,001 bytes; a WebP of 200 x 60 px; `fetched_on` `30.12.2026`; `wide` `yes` | load, once per fault | exit 1 and `logos.csv line 2:` with `no identifier`; `bad file name`; `a.webp is not WebP`; `a.webp is larger than 20000 bytes`; `a.webp is not 56 x 56 px`; `bad date`; `wide is not true or false` | holdout |
| AC-9 | An empty folder F2 | load F2 | exit 1 and `No logos.csv in F2` on stderr | holdout |
| AC-10 | Loaded | load of a folder whose `logos.csv` lacks the column `wide` | exit 1 and `logos.csv: wrong columns` on stderr | holdout |
| AC-11 | No logo stored; a folder with one row, whose `isin` cell holds the ISINs of A and of C | load | the last line ends with `1 left out`, and the query for A and C gives `{"logos": {}}` | holdout |
| AC-12 | No logo stored; a folder with two rows, both with the ISIN of A, with different pictures | load | `1 new, 0 changed, 0 unchanged, 0 removed, 0 without a company, 1 left out`; the query for A gives the picture of the first row | holdout |
| AC-13 | No logo stored; a folder with one row with the ISIN of A and the CIK of B | load | A has the picture, B has none | holdout |
| AC-14 | Loaded | the query with the registry id of A, the ISIN of A, the registry id of B, the id of C and `nobody` | `logos` has exactly the first three refs, spelled as asked; the first two have the same `image`; `wide` is false, false, true | holdout |
| AC-15 | A has the `UNIVERSE` alias `ALPHA_OLD` | the query with `alpha_old` | the logo of A under `alpha_old` | holdout |
| AC-16 | Loaded | the query for A | the bytes behind `data:image/webp;base64,` are those of A's file | holdout |
| AC-17 | | the query with 0 and with 101 refs | 422 both times | holdout |
| AC-18 | Sign-in is on | the query without a token; with the token of a viewer | 401; 200 | holdout |
| AC-19 | Two companies with a logo each | they are merged | the one that stays has its own logo | holdout |
| AC-20 | Only the company that goes has a logo | they are merged | the one that stays has that logo | holdout |
| AC-42 | Only the company that goes has a logo; they are merged | the query with the id of the company that went | its logo, under that id | holdout |
| AC-43 | 100 companies with a logo | the query with 1 and with 100 refs | the same number of SQL statements | unit |
| AC-21 | 100 and 300 seeded companies | `perf_budget.py check` | the query has a budget with `flat` true, and the check passes | unit |
| AC-22 | 4,000 companies, all with a logo | the nightly time of the query with 100 refs | below 400 ms | unit |
| AC-23 | Journey: loaded | Companies is opened from the navigation, A's row is clicked, the page is reloaded | the row of A shows the logo in front of the name, and so does the `h1` "Alpha Energy AG", also after the reload | holdout |
| AC-24 | Loaded | Companies is open | the tile of B shows `B`, that of C `G`, and no picture | holdout |
| AC-25 | Loaded | the company page of B is open | the tile in front of the `h1` shows the logo | holdout |
| AC-26 | Loaded, the query is held back | Companies is open | the names stand, the tiles are empty and 20 x 20 px | holdout |
| AC-27 | As AC-26, then the query answers | | no row and no name has moved by a pixel | holdout |
| AC-28 | The query answers 500 | Companies is open | the tile of A shows `AE`; the page shows no error | holdout |
| AC-29 | 300 companies in the list | Companies is open and has not been scrolled | the refs asked for are fewer than 100 and none is asked for twice | holdout |
| AC-30 | As AC-29 | the list is scrolled to row 100 and back up | no ref is asked for twice | holdout |
| AC-31 | Loaded | a screen reader's name of the link in A's row and of the `h1` | "Alpha Energy AG" for both | holdout |
| AC-32 | Loaded | the tile in a row and in a heading, in Marine and in Schneeweiß | 20 px with 4 px corners and 28 px with 6 px corners; the ground of a logo is white in both | holdout |
| AC-33 | Loaded | Portfolio Analytics, Holdings is open | the row of A shows the logo | holdout |
| AC-34 | Loaded | the holdings are saved as a file | the file has the same columns and cells as without logos | holdout |
| AC-35 | The names "Siemens AG", "Procter & Gamble Co", "A", "The Group", "3M Company", "Bank of America Corp." | their initials | `S`, `PG`, `A`, `T`, `3`, `BA` | unit |
| AC-44 | As AC-29, loaded, A among the first rows; only the first query answers 500 | the list is scrolled to row 100 and back up | the tile of A shows its logo | holdout |
| AC-45 | Loaded; a portfolio with A and a cash position | Holdings is open | the cash row has no tile, and its name starts at the same x as the text "Alpha Energy AG" | holdout |
| AC-46 | Loaded; B's page has a relation to A | Relations of B is open | the logo of A stands in front of its name | holdout |
| AC-47 | A contact of A | `#/companies/<A>/stewardship/<contact>` is open | the logo of A stands in front of the `h1` | holdout |
| AC-36 | Slice 2; the demo pack; the folder of AC-37 with `wide` false in every row, loaded | Security Master, the comparison of a benchmark and a portfolio widget that lists companies are open | in the places of slice 2 every company with an ISIN shows its drawn logo, every other one its initials | evaluator |
| AC-48 | As AC-36 | an Argus run, an Argus project of each kind in the pack, and one company of it are open | as AC-36 | evaluator |
| AC-49 | As AC-36 | Risks by company in Theme Lab is open | as AC-36 | evaluator |
| AC-50 | As AC-36 | the engagement companies, one company's panel, and a company in Voting Analytics are open | as AC-36; the panel has no round mark for the company | evaluator |
| AC-51 | Slice 2; an answer of Ask with rows by company | it is shown | a row whose company has a logo shows it, one without shows its initials | unit |
| AC-37 | The demo pack; a folder of drawn pictures for every company with an ISIN, made by `backend/scripts/draw_logos.py <folder>` (part of slice 1); `main` and this change on the same computer | Companies, and Holdings of the largest portfolio, are opened 10 times each | the median time until the first row's name shows is at most 50 ms above that of `main`; the PR states all four medians | evaluator |
| AC-38 | As AC-37 | the same screens at 390, 1024 and 1440 px | the pages do not scroll sideways | evaluator |
| AC-52 | As AC-37 | the same screens at 1440 px | no name that was whole on `main` is cut | evaluator |
| AC-39 | Loaded | any screen with logos is open | the browser asks no address outside ARP | holdout |
| AC-40 | | the files of the pull request | no picture of a real company's logo | evaluator |
| AC-41 | A has a contact with "Jane Doe" | the Stewardship tab of A is open | the mark in front of "Jane Doe" shows `JD`, is 24 x 24 px and has a corner radius of 50% | holdout |

Must not change: the text, search, order and target of a company's name (AC-23, AC-31), file exports (AC-34), the marks of people
(AC-41), and the loading time of the lists (AC-37).
