# Company risks

Status: Approved by the owner on 2026-12-28 on the clickable prototype https://claude.ai/artifact/Em7hfaifA1H7ifyszYPMxx ("Ja, ein Agent, so bauen").
Prepared for `main` on the owner's word of 2026-12-28. It builds on `2026-12-27-research-folder.md`.

## Goals

1. ARP collects what many companies call a risk in their annual reports, sorts it into fixed categories and shows who names what.
2. A person sees which risks, companies and sectors are alike, what companies do about a risk and what changed over three years.
3. A risk leads on into research: theses with evidence for and against, a calculation per company, and a research folder.
4. Collecting and sorting cost nothing. Only theses use the language model, and a person starts them.

## Non-goals

- How likely a risk is, prices, market values and advice to buy or sell.
- Companies that file nothing at the SEC, and other parts of the report than the section on risks.
- A language model that reads every statement. It would sort better but costs money.
- A valuation of banks, insurers and real estate companies: their cash flows need another model.
- The older reports of several sectors at once. One sector is kept; reading another replaces it.
- Costs that companies report for other risks than tariffs, and in other currencies than US dollars.
- The "risk x%" of a signal on the Theme Radar. The prototype replaces it with real risks; it stays until a signal names stored companies.

## Design

Code: `arp/domains/rd_lab/company_risks/`. Pages: `#/risks`, group "Company risks" in the left pane of Theme Lab.

- **Categories.** 7 areas after Dolphin and others (arXiv 2601.15247, CC BY 4.0), below them 54 categories written for ARP. Each one is
  tied to a line of the valuation: prices, sales volume, costs, capital spending, cost of capital, tax rate, or no cash effect.
- **Statements.** A statement is a heading that names one risk and the text below it. A report without headings of their own is cut at
  the first sentences of its paragraphs.
- **Sorting.** Headings whose words fit exactly one category teach a regression how each category is worded. It learns from all stored
  reports, also when fewer are kept. A statement gets a first category from 50 % up and a second one from 30 % up; otherwise it "fits
  nowhere". `scripts/risk_mapping_check.py` measures it: of 393 statements Claude had read, held back in five parts, 71 % got the same category
  and 79 % the same area (28 Dec 2026, demo data). An earlier 80 % on 130 statements cannot be repeated and no longer counts. The pages say
  so where companies are counted. It needs the extra `arp[risks]` (scikit-learn).
- **Similar** has three meanings: similar words, named by the same companies more often than chance gives, same line of the model.
- **Measures** are found by a rule. In a sample about three of four were real ones; the page says so.
- **Years.** The two annual reports before the newest one are loaded from the SEC, one after the other, and kept. Statements that repeat
  from year to year keep their category. A company counts when all three reports have at least 8 statements and none has more than 1.6
  times those of another.
- **Effect.** The same change for every company that names the risk, on its last reported year. Assumed: 70 % of costs move with volume,
  25 % tax, 8.5 % cost of capital, 2 % growth.
- **Reported tariffs.** A rule looks through the whole annual report for a US dollar amount next to the word tariff. Forecasts, payments
  and refunds are no cost. The first cost per company stands beside its last reported year with the quoted sentence. Utilities are left
  out: there a tariff is a price. It belongs to a collection, so an older one has to be collected again. In the 679 stored
  reports it found 16 costs; read by hand, all 16 are costs of tariffs, some only the increase over the year before.
- **On the pages of a theme.** Results: per company the four risks that the fewest others name, with what it does about them; a theme
  whose companies are not collected leads to Collection with the theme chosen. Theme Graph (a box) and Drivers: which companies name one of its
  words in the section on risks, each with the sentence. The search runs on the stored reports and takes one to two seconds.
- **Theses.** The model reads at most 40 statements. Code compares every quote with the report and every number with its quote.
  Evidence that does not hold is left out and named; a thesis without any evidence is left out.
- **Company value.** The calculated research folders of a company are put one after the other into one valuation. A cause on the same line
  counts once. Figures, growth and cost of capital come from the newest folder.
- **Storage.** JSON documents, namespace `company_risks`; older report sections in `sec_older_section`. A running collection replaces the
  finished one only at the end. Names, the decision about the candidate category and decided theses outlive every collection.
- **Work** runs as job `company_risks` in the worker. An error, or a job that got lost, is written where the person looks.

## Acceptance

Rows marked `holdout` need no language model and no SEC: collecting reads the stored annual reports. AC-24 needs a stand-in for the model.
The other rows are checked by the builder's own tests.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | A risk section with a heading per risk, a page number and "Table of Contents" between them; one without headings of their own | cut | one statement per heading without page number and contents line; one per first sentence | unit |
| AC-2 | "Our variable rate debt exposes us to interest rate risk."; "Our substantial debt and rising interest payments could limit us." | sorted | Interest rates; Debt | unit |
| AC-3 | Three companies with six statements, one of them about past losses | collected | six statements, each company names exactly the categories of its headings, one fits nowhere, one company behind the candidate | holdout |
| AC-4 | A collection is running | collect is started again | 409; the finished collection stays readable until the new one is done | holdout |
| AC-5 | Scope: a sector; a theme with one company included and one excluded; a sector nobody is in; a sector without a name | collected | its companies only; the included one only; 422; 422 | holdout |
| AC-6 | A renamed category; the candidate added | collected again | the name stays; "Losses and swings in results" is the 55th category and has its statements; an empty name brings the old one back | holdout |
| AC-7 | A viewer | reads; collects, compares years, asks for theses, decides, renames, opens a folder | 200; 403 each | holdout |
| AC-8 | A job that is lost | swept | the work is `failed` with "The work was interrupted. Start it again."; the finished collection stays | unit |
| AC-9 | A sentence that says the company hedges; one that says it may not be able to | measures are looked for | Hedging with the sentence; nothing | unit |
| AC-10 | The same statement in three reports, one word changed; a statement only in the newest report | the years are compared | nothing new for the first; the second is new | unit |
| AC-11 | Reports with 30, 10 and 10 statements | the years are compared | the company is left out | unit |
| AC-12 | One older report the SEC does not have (404); a refusal (403) | the years are read | only that company is left out; the work stops with the reason | unit |
| AC-13 | Revenue 1,000, operating income 100, capital spending 50, long-term debt 400, free cash flow 60 | costs +1 %; volume -10 %; interest +1 point | income -9, cash -6.75, value -11.25 %; income -37; cash -3, value -5 % | unit |
| AC-14 | A company without reported operating income; one with a negative free cash flow | the effect is calculated | not calculated and counted as "do not report"; no change in value shown | unit |
| AC-15 | A financial company names the risk | the effect is calculated | it is counted as needing another model | unit |
| AC-16 | Evidence whose number is not in the quote, whose quote is not in the report, whose statement does not exist | checked | each is left out and named with the reason; a thesis with none left is left out | unit |
| AC-17 | An open thesis | Research; later Watch; then Research again | one research folder with the thesis, the quotes and the companies, no run started; the same folder again | holdout |
| AC-18 | Decided theses | theses are proposed again | they stay, only undecided ones are replaced | unit |
| AC-19 | Two calculated folders of one company with the same cause on the same line | the value is read | it counts once; the second one says "'copper price' is counted already" | unit |
| AC-20 | A company that does not name the risk | a folder is opened for it | 404 | holdout |
| AC-21 | The left pane | the candidate is open and two theses wait | 3 at All risks, "Waiting for you"; without a company behind the candidate it is not counted | unit |
| AC-22 | No collection yet | any page besides Collection | "No risks collected yet" with a link to Collection | unit |
| AC-23 | Similar risks | each of the five views, each meaning | names and groups do not overlap; Tree and Matrix are missing for "Same line of the model" | unit |
| AC-24 | The stored annual reports | `#/risks`: One sector, Start collection; All risks, a risk, What they do, Theses, Model; Propose theses, Research it | the steps fill in, the pane counts the theses, the research folder opens; after a reload everything is as it was | holdout |
| AC-25 | A collection | `#/risks/companies`, a dot, Research, Open a research folder | the folder "company: risk" opens at Sources; the tab Research lists it as "not calculated yet" after a reload | holdout |
| AC-26 | Sentences with a cost, a forecast, another currency, savings against tariffs, an impairment beside them, a refund, a utility | looked through | the amount in USD m only for the cost; the refund is kept as a sentence; nothing for the others | unit |
| AC-27 | A cost of 25 beside revenue 1,000 and operating income 100; a loss; no figures | Model, "What companies report" | 2.5 %, 20 % (25 of 125); "Loss"; "–" | unit |
| AC-28 | A theme with one included company in the collection, one without a stored report, one excluded | Results | its rarest risks first with the measure; "1 company of the theme is missing here" | holdout |
| AC-29 | A theme whose companies have reports that are not collected | Collect their risks | Collection opens with this theme chosen and says that the new collection replaces the one shown | unit |
| AC-30 | "nickel ore" in one report, "attack" only inside "cyberattack" | a box or a driver is opened | the company with its sentence; none | holdout |
| AC-31 | A thesis whose title, reason or line states a number that none of its quotes states | proposed | it is left out and named; years and counts of the evidence are no such numbers | unit |

Must not change: a research folder without a risk behaves as before; the Data Hub's newest report and its sections stay as they are
(tests of `2026-12-27-research-folder.md` and `sec-filings`).
