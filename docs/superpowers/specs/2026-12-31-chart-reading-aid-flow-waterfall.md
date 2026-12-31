# Reading aid, revenue flow and one waterfall chart

Status: Approved by the owner on 2026-12-31
Slug: `chart-reading-aid-flow-waterfall`
Risk: `risk:normal`. No table, column or Alembic revision, no new dependency, no model call. One response gets one more field.
Size: `M`, three slices, one PR each, in any order. Each PR says `Spec: chart-reading-aid-flow-waterfall` and has a line `Rows:` with its ids from "Slices".

## Summary

For analysts who read figures in ARP. Three things get easier to see. On a line chart, all values of a month or year can be read at once instead of dot by dot. In Theme Lab, the panel of a company shows as a flow which of its businesses make up the share of revenue that counts. What moves a company's value is shown by one waterfall chart, with a sign and a colour for plus and minus, on the page of a company's risks and in the calculation of a research folder.

## Basis

The owner picked these three from the charts of Bklit on 2026-12-31 (tap "Ja, alle drei"), saw them as a prototype and chose "Alle drei" for ARP. No Tailwind and no chart library ("ok. kein tailwind"): they are drawn like the other widget charts.

Prototype: https://claude.ai/artifact/RyCEocL8rBU82mdmjSRPMA. It fixes how the charts look and answer. Its page around them, its companies and its headings are not part of the change. Where the two differ, this spec counts.

## Decisions taken (defaults; any can be changed before approval)

1. **The reading aid is on every line chart** drawn by `WidgetChart`: Portfolios, StewardIQ figures, Voting Analytics, Proxy Desk, and reports shown on the screen. There is no switch for it.
2. **The flow shows one company, not several as in the prototype.** Companies print their revenue in different currencies and units, and ARP does not convert them here.
3. **The flow is drawn only when it agrees with the share on the page.** The amounts are printed text in the reading. If they cannot be read as numbers of one unit, or do not give the share shown above them, the list of today stays, alone.
4. **The waterfall gets a second place**, the step Calculation of a research folder. It has the start, the effects and the end already, as numbers.
5. **"Export" gives a CSV file** for the two new charts. Excel, PowerPoint and PDF stay with the widgets that have them today.

6. **Small numbers stay honest.** A step that is written as 0 has no sign, and the axis says so when it does not start at zero.

## Non-goals

- "Flow" on the page All risks of Company risks. It is a flow chart already, with its own list below it, and stays as it is.
- `EmissionsBands`, small multiples, sparklines and charts that are not drawn by `WidgetChart`. The reading aid is only on the chart type `line`.
- New chart types in "Edit". Waterfall and flow cannot be picked for a widget.
- Flows over several companies or for a portfolio.

## Slice 1: reading aid on line charts

`WidgetChart` adds the aid when it draws the type `line`; `Picture` alone, which the portfolio exports use, does not have it. The vertical line, the mark on the axis and the box are in the page only while a point is picked, so files and slides made from `WidgetChart` do not show them either. The lines, dots, values, legend and axes do not change.

**What it does.** The pointer anywhere between the left edge of the first point's slot and the right edge of the last one picks the nearest point in time (a slot is the plot's width divided by the number of points). At that point there is a vertical line, its label on the axis is marked, also when the axis leaves that label out for want of room, its dots are larger, and a box shows its values. The tip of a single dot is no longer shown on line charts.

**The box.** First the label of the point. Then one row per series: colour, name, value in the figure's `format`, and the change against the point before. The largest value is first; equal values keep the order of the series; a series without a value is last and has "–". A dashed series (a target) has a row too. The change is a sign ("+" or "−"), then the absolute difference in the figure's `format`; if that text ends with "%", the "%" and a space before it become " pts". A change whose text has no digit other than 0 reads "0", with " pts" where it applies. Without a value at this point or at the one before, the change is empty. Last line: "Right: change from <label of the point before>", left out at the first point. The box stands right of the line, or left of it when there is no room, and never leaves the chart.

**With a finger.** Touching or dragging sideways picks the point; the page still scrolls up and down. The box stays until the person touches outside the chart.

**With the keyboard.** A chart whose points open nothing is one tab stop. Left and Right move by one point, Home and End go to the first and last, Escape closes the box. It opens at the last point. It is a `slider` whose `aria-valuetext` is "<label>: <name> <value>, …" in the order of the box ("no value" for a missing one).

**Charts where at least one point opens something** (`onOpen`) have no slider. The points that open something stay buttons with their tab stops and names; the others answer to the pointer and the finger, and their values stand in the table. Focus on such a button shows the aid at its point, and a click on a dot opens the same as today.

With `prefers-reduced-motion` line and box jump instead of gliding.

## Slice 2: one waterfall chart

New in `components/charts/widget/`: a waterfall that is given a start, steps and an end, each with a name and a number, and a function that writes a number without a sign. It is wrapped in `paletteStyle("App")`, as is the flow of slice 3; there is no choice of palette.

**Drawing.** Start and end are grey (`--c5`), a step up is `--c0`, a step down `--c1`, never amber or a status colour. Above a start, an end and a step up stands its number, below a step down; the waterfall puts "+" or "−" before a step, and "−" before a start, an end, a level or an axis number below zero. If the text of a step has no digit other than 0, it reads "0" without a sign and the bar is a line 2 px thick. A dashed line joins the end of each bar to the next one. Each bar is a tab stop with the role `img` and the name "<name>, <number>", for a step "<name>, <number>, from <level> to <level>"; its tip has the same on separate lines.
Columns only where each has at least 72 px and every name fits on two lines, else one row per bar with the name at the left, on as many lines as it needs.

**Axis.** It starts at zero, or below when a level is negative. Only if the lowest level is above 60 % of the highest does it start higher; then start and end have a gap across the bar, and the note says "The axis starts at <number>, not at zero."

**Around it.** The widget frame with a title, "Chart" or "Table" (a chart at first) and "Export". The table has the columns Step, Change, Level; the first and last row have no change. The export is `<title in lower case with hyphens>.csv` with these columns and the numbers as they are stored, without rounding.

**Company risks, "Effect on value".** It replaces the chart of today. Title "Effect on value", second line the unit. "Value today", one step per entry of `steps` in their order, "With these risks". The note keeps "The size of a step depends a little on the order." The sentence above it, "Not in the value" and the text below stay.

**Research folder, Calculation.** It stands above the table "What each effect does alone", which stays. Title "From the value without to the value with the effect", second line company and unit. "Without the effect" (`before.enterprise_value`), one step per entry of `effects` with its `cause` and `value_change`, then a step "Together" with `joint_change` unless `num` writes it as 0, "With the effect" (`after.enterprise_value`). With the step "Together" the note says "Each step is what the effect does alone. “Together” is what only all of them explain." Without `after` the chart is left out. It follows the company chosen in the tabs.

## Slice 3: the flow of a company's revenue

**Backend.** `ReadingBusiness` in `GET /themes/{taxonomy_id}/{version}/ratings/{company_id}/reading` gets `amount`, a number or null. It is worked out when the reading is read; nothing is stored. All businesses of a reading have an amount, or none has.

1. The amount is the first number in `revenue`: digits with "," for thousands and "." for decimals.
2. All have one if there are at least two businesses, each `revenue` has a number, the rest of the text (without that number, spaces and capitals ignored) is the same for all, no amount is negative or in brackets, and their sum is above 0.
3. And the shares agree: the amounts that match `fully`, in percent of the sum, are within 1.0 point of `share_low`; `fully` and `partly` together within 1.0 point of `share_high`. Without `share_low` or `share_high` none has an amount.

Example: Itron with "$447,081 thousand (2025)" partly, "$1,557,321 thousand (2025)" partly, "$359,743 thousand (2025)" partly, "$3,049 thousand (2025)" no, and a share of 0 to 99.9 gets 447081, 1557321, 359743 and 3049.

**Theme Lab, the panel of a company, Exposure.** Under "The calculation" and its sentence stands the flow, with "Chart" or "Table" (a chart at first) and "Export". "Table" is the list of today. Without amounts there is only the list, without the switch and without "Export".

The flow goes from the company to its businesses and on to "Counts", "Counts partly" and "Does not count"; an outcome without a business is left out. Businesses are ordered by outcome in this order, then by amount, the largest first. A bar or band is as high as its share of the sum. A business shows its name and `revenue` as printed, an outcome its name and its share, rounded to a whole percent, "<1 %" when it is above 0 and below 1. Colours: `--c0`, `--c3`, `--c5`, never amber.
Below 480 px, as in the panel, the company is a heading and the flow has two columns. Names are not cut off; they take as many lines as they need. Labels are moved apart where bars are thin. A bar is at least 2 px high, also for the amount 0, and the area that answers is at least as high as its label.

Pointing at a bar or band lights up what belongs to it and fades the rest; a click on a bar keeps that, a second click or Escape ends it. The bars are buttons (`aria-pressed`), one tab stop together; the arrow keys go from one to the next. They are named "<business>, <revenue>, <outcome>", "<outcome>, <share> %" and "<company>".

The export is `<company in lower case with hyphens>-revenue.csv` with the columns Business, Revenue, Amount, Counts; the last one holds "Counts", "Counts partly" or "Does not count".

## Slices

| Slice | What | Rows |
|---|---|---|
| 1 | Reading aid | AC-1 to AC-12, AC-39 to AC-41 |
| 2 | Waterfall, Company risks, research folder | AC-13 to AC-24, AC-42 to AC-45 |
| 3 | `amount`, flow in Theme Lab | AC-25 to AC-38 |

`DESIGN.md`, "Charts", gets one line per slice: every line chart has the reading aid; the waterfall and the flow of the shared set are used for new ones. Slice 3 commits the regenerated API contract.

## Acceptance

No row of an earlier spec is superseded. "Seeded" means a finished theme run with a stored reading in slice 3, and in slice 2 a research folder with the step Calculation done and two effects; for AC-20 and AC-21 it is about a risk of the company.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | A line chart with 2024 and 2025; A 10.0 % then 12.5 %, B 20.0 % then 19.0 %; `format` one decimal and "%" | the pointer is in the slot of 2025, not on a dot | the box reads 2025; B 19.0% −1.0 pts; A 12.5% +2.5 pts; "Right: change from 2024" | unit |
| AC-2 | As AC-1 | the pointer is in the slot of 2024 | the box has both values, no changes and no last line | unit |
| AC-3 | As AC-1, B without a value in 2025 | the pointer is in the slot of 2025 | A is first; B is last with "–" and no change | unit |
| AC-4 | As AC-1, `format` "$1.2m" style, A 1.0 then 1.2 million | the pointer is in the slot of 2025 | the change of A reads "+$0.2m" | unit |
| AC-5 | A line chart with a dashed target | the pointer is over it | the target has a row in the box | unit |
| AC-6 | As AC-1 | Tab, then Left, then Escape | the box opens at 2025, moves to 2024, closes; at 2024 `aria-valuetext` is "2024: B 20.0%, A 10.0%" | unit |
| AC-7 | A line chart whose points open something | a dot is clicked | the same opens as before | unit |
| AC-8 | As AC-7 | its elements are read | each point that opens something is a button with its name; there is no element with the role `slider` | unit |
| AC-9 | A line chart of a portfolio, no point picked | it is exported as a picture | the picture has no vertical line and no box | unit |
| AC-10 | Demo pack, a portfolio with an "Over time" chart as a line | the pointer moves across the chart | line, axis label and box follow from point to point, and the box stays inside the chart at the first and last point | evaluator |
| AC-11 | As AC-10 at 390 px with touch | a finger drags sideways, then up | the box follows sideways; upward the page scrolls | evaluator |
| AC-12 | Bar, small multiples and stacked charts on the same pages | the pointer is on a mark | the tip of the mark is shown as before | evaluator |
| AC-13 | Start 100, steps "Copper" −20 and "Price" +5, end 85, wide enough for columns | the chart is drawn | 100, −20, +5, 85 stand on it, and the bar of Copper runs from 100 to 80 | unit |
| AC-14 | As AC-13 | Copper has the focus | the tip reads Copper, −20, from 100 to 80 | unit |
| AC-15 | Levels between 50 and 100 | the chart is drawn | the axis starts at 0 and there is no note about the axis | unit |
| AC-16 | Levels between 90 and 100 | the chart is drawn | the axis starts above 0 and at or below 90; the note names that number; start and end have a gap | unit |
| AC-17 | A level of −10 | the chart is drawn | the axis includes −10 and 0, and the level reads "−10" | unit |
| AC-18 | As AC-13 | "Table" is chosen | rows: start, no change, 100; Copper, −20, 80; Price, +5, 85; end, no change, 85 | unit |
| AC-19 | As AC-13 | "Export" is pressed | a CSV file with the header Step, Change, Level and the four rows | unit |
| AC-20 | Seeded | Company risks, By company, the company, Effect on value; then "Table"; then a reload | first the chart from "Value today" to "With these risks" with every cause of the API's `steps`; then the same as a table; after the reload the chart | holdout |
| AC-21 | As AC-20 | the page is open | above the chart "With these 2 effects the value of <company> goes from <before> to <after> <unit>, <change>%."; below it "A cause counts once when two folders name it in the same words." | holdout |
| AC-22 | A calculation with two effects of −30 and −10 and a joint change of 2; value 1,000, then 962 | Calculation is open | steps −30, −10, "Together" +2 between 1,000 and 962, and the note about "Together" | unit |
| AC-23 | A calculation with one effect and a joint change of 0 | Calculation is open | no step "Together" and no note about it; the table "What each effect does alone" is there | unit |
| AC-24 | Both pages at 1440, 1024 and 390 px, dark and light, with a cause of 60 characters | looked at | nothing overlaps or is cut off, no sideways scrolling, no amber in the chart | evaluator |
| AC-25 | Seeded: the four businesses and the share of the Itron example | `GET …/reading` | `amount` is 447081, 1557321, 359743, 3049 | holdout |
| AC-26 | Seeded: as AC-25, one `revenue` in million instead of thousand | `GET …/reading` | every `amount` is null | holdout |
| AC-27 | Seeded: as AC-25, one `revenue` "not stated" | `GET …/reading` | every `amount` is null | holdout |
| AC-28 | Seeded: two businesses "$60 million" fully and "$40 million" no; both models say 75 % | `GET …/reading` | every `amount` is null | holdout |
| AC-29 | As AC-28, both models say 60.9 %; 61.1 % | `GET …/reading` | 60 and 40; null | unit |
| AC-30 | One business; an amount in brackets; no share | the amounts are worked out | null in each case | unit |
| AC-31 | Seeded: "$60 million" fully, "$25 million" partly, "$15 million" no; share 60 to 85 | Result, "Source" of the company | the flow shows the three businesses, "Counts" 60 %, "Counts partly" 25 %, "Does not count" 15 % | holdout |
| AC-32 | As AC-31 | "Table" is chosen, then the page is reloaded and the panel opened again | the list of today; then the flow | holdout |
| AC-33 | As AC-28 | Exposure is opened | the list as today, no "Chart" and no "Export" | holdout |
| AC-34 | As AC-31 | "Export" is pressed | `<company>-revenue.csv` with the header Business, Revenue, Amount, Counts and three rows, the first "<name>,$60 million,60,Counts" | unit |
| AC-35 | As AC-31 | the bar "Counts" is clicked, then clicked again | the other bands fade and `aria-pressed` is true; then nothing is faded | unit |
| AC-36 | As AC-31 | Tab into the flow, then Down | the focus goes from the first bar to the second | unit |
| AC-37 | As AC-31, no business matches partly | Exposure is opened | "Counts partly" is not shown | unit |
| AC-38 | The panel at 1440, 1024 and 390 px, dark and light, with eight businesses, one of them 0.1 % and one with a name of 60 characters | looked at | no label overlaps another or is cut off, no amber in the chart | evaluator |
| AC-39 | As AC-1 | the pointer is on a dot | the box is shown, and no tip of the dot | unit |
| AC-40 | As AC-7 | a point's button gets the focus | the box shows that point | unit |
| AC-41 | A line chart of the StewardIQ figures, a widget that opens as a line | the board is exported | the file has no vertical line and no box | evaluator |
| AC-42 | A step of −0.3 with whole numbers | the waterfall is drawn | the step reads "0" without a sign | unit |
| AC-43 | Seeded | the folder, Calculation; then "Table"; then a reload | the chart from "Without the effect" to "With the effect" with both causes; the same as a table; after the reload the chart | holdout |
| AC-44 | A calculation without `after` | Calculation is open | no chart; the cards and the cash flows as before | unit |
| AC-45 | A calculation of two companies | the tab of the second is chosen | start, steps and end of the second company | unit |

Must not change: what the points of a chart open (AC-7), exported pictures (AC-9, AC-41), tips of other charts (AC-12), the texts of "Effect on value" (AC-21), the table of the calculation (AC-23), the list of businesses (AC-32, AC-33).
