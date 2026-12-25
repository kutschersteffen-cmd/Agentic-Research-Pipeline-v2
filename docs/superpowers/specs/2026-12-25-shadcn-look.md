# shadcn look and behaviour for the shared controls

Status: Approved. The owner chose every component and decided all 14 conflicts with `DESIGN.md` in the prototype (25 Dec 2026, 12:25 Berlin). The acceptance table was checked with the spec-critic (28 findings, worked in) and released by the building thread under the owner's standing rule for specs.
Slug: `shadcn-look`
Risk: `risk:normal`, all four slices. No database change, no stored data change.
Size: `L`, four slices, one PR each, in this order. Each PR says `Spec: shadcn-look` and a `Rows:` line with single ids.
Prototype: https://claude.ai/artifact/LxGjxz1QJDgtsTmuLYGn1t (switch on `Neu`). It fixes look and wording; this spec wins where they differ.

## Summary

The owner compared every shadcn/ui component with ours and picked 29. This spec builds them into the shared controls of ARP, so that every screen gets the look, and buttons, menus, windows and lists work with the keyboard the same way everywhere.
ARP keeps its own CSS and its colours. Tailwind and the shadcn command line are not used. The behaviour comes from `@base-ui/react`, the library shadcn itself is built on.
Thirteen rules of `DESIGN.md` change with it; slice 1 rewrites them.

## Decided by the owner (25 Dec 2026, in the prototype)

| # | Topic | Rule from now on |
|---|---|---|
| 1 | Button text | 14px text, 10px side padding, 32px high; a press moves the button 1px down, it no longer shrinks |
| 2 | Column heads | Geist 14px, weight 500, ink, no capitals, 40px high |
| 3 | Sorting | a sort icon in every column head that sorts |
| 4 | Frame round a table | **stays as it is**: no outer frame |
| 5 | Empty page | dashed edge, no fill |
| 6 | Corners | menus and popovers 8px, short messages 16px; cards and windows stay 12px |
| 7 | Checkbox | 4px corners |
| 8 | Text fields and selects | 14px text (16px on touch), 10px side padding, no fill in the light theme |
| 9 | Foot of windows and cards | a grey band with a line above it for the buttons |
| 10 | Closing a window | an X at the top right, in every window except a question |
| 11 | Small text | 12px in tooltips, on keys, in menu headings, on avatars and under an attachment's name |
| 12 | Focus | a 3px ring at 45% of the accent, directly at the control |
| 13 | Locked buttons | 50% opacity, in their own colour |
| 14 | Path | stands in the title bar, in place of the title |

**The 29 parts, by slice.** 1: button, button group, card, checkbox, collapsible, accordion, empty, field, input (as part of field), native select, kbd, scroll area, table. 2: dialog, alert dialog, dropdown menu, popover, toast, tooltip. 3: select, combobox, data table, switch, slider. 4: breadcrumb, avatar, attachment, progress, input group. Not built: questionnaire (see Non-goals).

Supersedes: `transition-intel-linear` AC-14, AC-22 and AC-29; `app-layout-linear` AC-26; `barriers-plan-pages` AC-6 and AC-18 where they use the link `Back to Transition Barriers`; `landing-linear` AC-16; and every earlier row that fixes 13px button or field text, mono column heads, a 2px focus outline or a `Back to ...` link on a page of decision 13. The test-writer retires what the full hidden run shows.

## Non-goals

- Tailwind, the shadcn command line, TanStack Table, a second icon set.
- The questionnaire. The agents cannot ask a question with set answers today, so there is nothing to show it on. It needs its own spec.
- Turning all 253 native selects into the new list. They get the look (native select); only the ones named in decision 6 change.
- Sorting for tables that cannot sort today, except the company list.
- Components the owner left out or did not pick (calendar, drawer, context menu, date picker, carousel and others).
- Layout changes on a page. Pages that "Find old screens" may remove get only what the shared parts give them.
- Colours. No colour token changes its value.

## Decisions

1. **Where it lives.** Looks change in the shared rules: `src/index.css`, `styles/shapes.css`, `styles/type.css`, `styles/scroll.css`. Shared parts live in `src/components/ui/`, one file per part, and are the only files that import `@base-ui/react`. The shared parts `ToolMenu`, `ExportMenu`, `FilterButton`, `voting/Menu`, `voting/DataTable`, `Fold`, `EmptyCard` and `useConfirm` keep their names and props, so their callers do not change. `Modal` changes (decision 8).
2. **Tokens.** New: `--r-menu` 8px, `--r-toast` 16px, `--r-check` 4px, `--text-2xs` 12px, `--text-control` 14px. `--r-xs` (2px) stays for tags and badges. The old rules are removed, not overridden.
   Values of the parts without a row in the owner's table: a *button group* (the actions of a widget head and of a policy rule) has no gap, one 1px line between two buttons and 8px corners only at its ends; a *key* (`kbd`) is 20px high with 5px corners on `--arp-hover`, without an edge; a *native select* has no browser arrow but ours, 16px, 10px from the right; the *scrollbar* is 10px wide with a round 6px thumb; the *foot* of a policy card is the grey band of topic 9; `.pe-empty` in the voting policy is replaced by `EmptyCard`.
3. **What a button is.** Decision 1 of the table holds for primary, ghost and danger buttons, `a.button-link` and row actions in tables (28px high, 14px text). Toggle bars, filter chips, tabs, links and icon-only buttons keep their size. On touch, buttons and fields stay 44px high.
4. **Column heads** follow the rule in every table, including Argus, which today states its own scale. A column of numbers keeps its head at the right.
5. **Focus.** The ring stands on every control that shows a focus today. A control with an edge also gets that edge in the full accent colour, so the focus reaches 3:1. Inside toggle bars and tabs, which cut what stands out, the ring lies inside.
6. **Lists to pick from.** The new list (`Select`) replaces the native select in: the bar of Figures, the case study list, Standard reports, the options of a presentation, the rule editor, the policy dialog and the company picker of a new extraction. A list you can type in (`Combobox`) replaces the four `datalist` fields (model in the extraction profile, company in Standard reports, person in Committees, country in the schema settings) and the two fields in `Filter`. In `FilterButton` every group (one to five of them, on Companies, Data Library and StewardIQ companies) becomes such a field with the placeholder `Any <group>` in place of its radio buttons. The model and person fields still accept a text that is not in the list; the company, country and filter fields do not. Companies whose name starts with the typed text stand first in the suggestions of Standard reports.
7. **Menus.** Menus of commands (Export, More, the tools of a widget) use the menu part: arrow keys, Home, End, typing a letter, Escape gives the focus back to the button. A pop-up that holds fields (Filter, options) uses the popover part.
8. **Windows.** `Modal` uses the dialog part. The X (`aria-label` `Close`) calls the same handler as Escape, so `onAskClose` still asks before work is lost. `Modal` loses `noClose` and gets `foot`: a caller whose last row holds buttons passes it there, and it stands in the grey band, the main button at the right.
   Windows with a form that had no X get one: New, Copy and Rename policy, New criterion, New and Edit rule, Start a run, Save fund group.
   Questions use a second shared part, `Question`, on the alert dialog: no X, a press outside does not close them, Escape means no. These are `useConfirm`, `Delete this field?`, `Hide this document?`, `Undo this load?`, `Send for release?`, `Follow ARP for all?`, `Remove <addon>?` and `voting/Ask` (`Open without saving?`, `Delete layout?`).
9. **Short messages** (`useToast`, the undo line of the policy engine) use one shared part at the bottom right, on a phone above the bottom bar. A message goes after 6 seconds; one with `Undo` stays until it is dismissed or the next one comes (new for the voting and figure widgets, where it goes after 6 seconds today); a `lasting` one, such as `The file is being made.`, stays until the next. The pointer or the focus on a message stops its 6 seconds.
10. **Tooltips.** One layer in the app shell shows the `title` of a control as a tooltip after 400ms on hover and at once on keyboard focus. The `title` attributes stay in the code; while the tooltip shows, the browser's own is held back. A shortcut in brackets at the end of a title (`Search or ask (Ctrl K)`) is shown as a key.
11. **Company list.** Company, Sector and Country sort. A first press sorts A to Z, the second Z to A, the third goes back to the order by revenue. `All companies` is loaded page by page, so the server sorts: `GET /api/company-list` takes `sort` (`name`, `sector`, `country`) and `desc` (default false); without `sort` the order is as today. Capital and small letters count the same: the server orders by `lower(<column>)` with collation `C`, the browser compares the lower-case texts by code point, so both agree. Rows without a value (null or empty; the text `Unknown` is a value) come last in both directions; ties are in ascending order of name, then id. The other scopes sort in the browser by the same rules. The sort is kept in the address (`sort`, `desc`), so Back and reload keep it.
12. **Sort icon.** Two arrows where a column can sort, one arrow up or down where it does. The voting tables get the same head.
13. **Path in the title bar.** The title bar of these pages shows the pages above as links, then the page's own title, which stays the `h1`. Their `Back to ...` link goes; other text in that line stays. All other pages keep their title and their link, among them the letter, preparation and case study pages of StewardIQ and `Policies & Pathways`.

    | Page | Links before the title |
    |---|---|
    | `#/library/document/<id>`, Add documents | Data Library → `#/library` |
    | `#/library/value/<id>` | Data Library → `#/library?kind=values` |
    | one company in Security Master | Companies → `#/securityMaster?tab=companies` |
    | one feed, the load wizard | Feeds → `#/feeds` |
    | one load | Feeds → `#/feeds`, the feed's name → `#/feeds/<feed>` |
    | `#/release/states/<id>` | Release → `#/release`, Earlier states → `#/release/states` |
    | Changes by position | Release → `#/release`; for a released state also its name → `#/release/states/<id>` |
    | portfolio preview of Release | Release → `#/release` |
    | a Transition Barriers cell | Transition Barriers → `#/transitionBarrier` |
    | a company's plan assessment | Plan Assessments → `#/transition/plans` |

    The links stand in a `nav` named `Breadcrumb`. On a phone only the last link and the title show; a long title is cut with an ellipsis.
14. **Avatars** (initials, 32px, 24px in a table) stand in front of a person in the People list of a company and in front of the company in its StewardIQ profile. The rule for initials is `initials()` as it exists.
15. **Attachments** of a new presentation are cards with an icon, the name, the kind (`Table`, `Image`, `Completed run`) and an X to remove them, in place of the plain list.
16. **Progress** of a run in the Argus overview is a thin bar before the count. The percentage moves into the bar's label for screen readers.
17. **Folds** (`Fold`) show an arrow at the right end that turns when open. They stay `details` elements.
18. **Size.** `@base-ui/react` 1.10.0, pinned. It is loaded with the parts that use it; the main script may grow by at most 170 KB (gzip) over the baseline. Slice 2 measures the baseline on `main` first and writes it into `frontend/scripts/bundle-size.json`; the frontend build job fails above baseline + 170 KB.
19. **Page-own copies.** A page style that repeats a value this spec changes (13px buttons, mono column heads, 12px menu corners, its own focus outline) is deleted in the slice that changes the value. A test counts what is left (AC-12).

## Slices

1. **Look.** Decisions 2 to 5 and 17, checkbox, native select, keys, empty page, card foot, button groups, scrollbar, `DESIGN.md`.
2. **Windows, menus, messages.** `@base-ui/react`, decisions 7 to 10.
3. **Lists and sorting.** Decisions 6, 11, 12, switch and slider in the voting policy screens.
4. **Page parts.** Decisions 13 to 16; the search field of the company list holds the search icon at the left and the count (`3,712 companies`) at the right, inside its edge.

Each slice changes the sentences of `DESIGN.md` for the topics it builds, so the file is never ahead of the app: slice 1 topics 1, 2, 5, 7, 8, 9 (cards), 11, 12, 13 and the front matter; slice 2 topics 6, 9 (windows), 10; slice 3 topic 3; slice 4 topic 14. That includes the sentences the new rules contradict elsewhere: `13px is the floor` with its exceptions, the Hairline Rule, the Page Bar Rule, `Not: ... in table heads ... on Cancel and Close`, the Shapes table, `a dashed edge marks something proposed` (an empty page is the exception) and the list of Do's and Don'ts.

## Acceptance

"The app" is the demo pack in the running app, 1440 x 900, light theme, unless a row says otherwise. "Draft rules" means: `#/proxybeacon/policy`, `Start from the draft rules`, `Save version`, so that nothing is unsaved.
The 14 screens: `#/companies?scope=all`, `#/companies/RWE`, `#/companies/RWE/stewardship`, `#/argus`, `#/argus/new`, `#/agent`, `#/agent?mode=presentation`, `#/agent?mode=reports`, `#/stewardiq/reports/figures`, `#/stewardiq/reports/case-studies`, `#/proxybeacon/policy`, `#/library`, a document of the library, `#/inbox`.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | `#/companies?scope=all` | the `Filter` button is measured | font size 14px, left and right padding 10px, height 32px, corners 8px | holdout |
| AC-2 | 1 | the same | the head `Company` is measured | first font family Geist, 14px, weight 500, `text-transform: none`, cell height 40px, colour as `--arp-ink` | holdout |
| AC-3 | 1 | `#/argus` | the first column head of the run list is measured | the values of AC-2 | holdout |
| AC-4 | 1 | `#/companies?scope=all` | the box round the table is measured | no border on any side | holdout |
| AC-5 | 1 | `#/proxybeacon/policy`, the house policy has no rules | the empty box is measured | 1px dashed border, transparent background | holdout |
| AC-6 | 1 | `#/argus/new` | a checkbox of the company list is measured | corners 4px, 16 x 16px | holdout |
| AC-7 | 1 | `#/companies?scope=all` | the search field is measured in both themes | text 14px; background transparent in light, as `--arp-card` in dark | holdout |
| AC-8 | 1 | a touch screen, 390 x 844 | the search field of `#/companies?scope=all` is measured | text 16px, height at least 44px | holdout |
| AC-9 | 1 | `#/companies?scope=all` | `Filter` gets the focus by Tab | outline 3px solid, offset 0, colour `--accent` at 45%; border colour `--accent` | holdout |
| AC-9b | 1 | `#/stewardiq/reports/figures` | the tab `Reports` gets the focus by Tab | outline 3px with a negative offset of 3px | holdout |
| AC-10 | 1 | `#/stewardiq/reports/case-studies`, nothing is released | the locked `Download all` button is measured | opacity 0.5, background as `--arp-btn` | holdout |
| AC-11 | 1 | `DESIGN.md` after slice 1 | it is read | it contains `10px side padding`, `Geist 14px, weight 500`, `3px ring`, `50% opacity` and `**Table:** no outer frame`; it no longer contains `dips to 97%`, `column heads Geist Mono 11px`, `fade disabled` | unit |
| AC-12 | 1 | all files in `frontend/src` | the style test runs | no rule sets a table head to the mono font and no rule gives a `button` 13px text, outside a list in the test that names a reason per entry | unit |
| AC-13 | 1 | the dark theme | AC-1, AC-2, AC-5 and AC-9 are repeated | the same results | holdout |
| AC-13b | 1 | `#/stewardiq/reports/figures` and `#/companies?scope=all` | the toggle bar and the tabs are measured | a toggle button is 26px high with 13px text, a tab 36px high, as before | holdout |
| AC-13c | 1 | `#/companies/RWE/ledger` | the line `Transition values` is pressed | the fold opens and its arrow at the right end is turned by 180 degrees | holdout |
| AC-14 | 1 | widths 1440, 1024 and 390, both themes, the 14 screens | each is opened | `document.documentElement.scrollWidth` is not larger than the window, and no text lies over another | evaluator |
| AC-15 | 2 | `#/companies?scope=all`, `Filter` pressed | the pop-up is measured | corners 8px | holdout |
| AC-16 | 2 | `#/stewardiq/reports/figures`, the focus on `Export` | Enter, then Arrow Down | the focus is on `Excel`, then on `PowerPoint` | holdout |
| AC-16b | 2 | the menu of AC-16 is open | End, then Home, then the letter `w` | the focus is on the last entry, on the first, on `Word` | holdout |
| AC-16c | 2 | the menu of AC-16 is open | Escape | the menu is gone and `Export` has the focus | holdout |
| AC-17 | 2 | the menu of AC-16 is open | its heading is measured | 12px | holdout |
| AC-18 | 2 | `#/proxybeacon/policy` | `New policy` is pressed | the window has a button named `Close` and a button `Cancel` | holdout |
| AC-18b | 2 | the window of AC-18 | its foot is measured | the background is not the window's, and a 1px line stands above it | holdout |
| AC-19 | 2 | the window of AC-18 | Tab is pressed 20 times | the focus never leaves the window | holdout |
| AC-20 | 2 | the window of AC-18 | `Close` is pressed; the window is opened again and Escape pressed | each time the window is gone and `New policy` has the focus | holdout |
| AC-21 | 2 | draft rules, then one rule switched off and not saved | the sidebar link `Inbox` is pressed, then a point outside the question | `Discard your changes?` is open, has no button `Close`, and stays open | holdout |
| AC-21b | 2 | a document of the library | `Hide from search` is pressed, then a point outside | the question `Hide this document?` stays open and has no button `Close` | holdout |
| AC-22 | 2 | a field window of the Schema Workbench with a changed text | the X is pressed, then `Keep editing` | the question comes as with Escape today, and the changed text is still there | holdout |
| AC-23 | 2 | draft rules | the first rule is deleted | a message with `Undo` stands at the bottom right, corners 16px, and is still there after 8 seconds | holdout |
| AC-23b | 2 | the message of AC-23 | `Undo` is pressed | the rule is back as the first one | holdout |
| AC-23c | 2 | a message without `Undo`, the pointer on it | 8 seconds pass, the pointer leaves, 7 more pass | it is still there after 8 seconds, and gone at the end | unit |
| AC-24 | 2 | 390 x 844, touch | AC-23 is repeated | the message lies completely above the bottom bar | holdout |
| AC-25 | 2 | any page | the pointer rests on `Search` in the sidebar for 600ms | a tooltip `Search or ask` with the key `Ctrl K` shows in 12px text; the button's accessible name is still `Search` | holdout |
| AC-25b | 2 | any page | `Search` gets the focus by Tab | the same tooltip shows within 100ms | holdout |
| AC-26 | 2 | the production build | the frontend build job compares the main script with `frontend/scripts/bundle-size.json` | it fails above the baseline + 170 KB (gzip) | unit |
| AC-27 | 3 | `#/companies?scope=all` | `Company` in the head is pressed | the first rows are those of `GET /api/company-list?sort=name`, and `aria-sort` is `ascending` | holdout |
| AC-27b | 3 | after AC-27 | it is pressed again | the first rows are those of `sort=name&desc=true`, and `aria-sort` is `descending` | holdout |
| AC-27c | 3 | after AC-27b | it is pressed again | the first rows are those of the list without `sort`, and `aria-sort` is `none` | holdout |
| AC-28 | 3 | the list sorted by `Country`, Z to A | the page is reloaded; then a company is opened and Back pressed | both times the order and `descending` are kept | holdout |
| AC-28b | 3 | `#/companies?scope=held` | `Country` is pressed | the rows are in the order of decision 11 | holdout |
| AC-29 | 3 | `GET /api/company-list?sort=sector&limit=200` | the pages are read to the end | the order of decision 11, companies without a sector last, each company once | holdout |
| AC-30 | 3 | the same with `desc=true` | the pages are read | sectors in reverse, companies without a sector still last | holdout |
| AC-31 | 3 | `GET /api/company-list?sort=revenue` | it is called | 422 | holdout |
| AC-32 | 3 | two seeded companies with a revenue fact and one without | `GET /api/company-list` is called without `sort` | larger revenue first, the one without last, as before | holdout |
| AC-32b | 3 | `#/companies?scope=all`, `Filter` | `ger` is typed under Country and `Germany` picked | the chip `Country: Germany` shows and every row has the country Germany | holdout |
| AC-33 | 3 | Standard reports, the report `Company` | `rwe` is typed, then Arrow Down and Enter | `RWE AG` is the first suggestion; then the field holds `RWE AG` and `Create report` is not locked | holdout |
| AC-34 | 3 | the same field, empty | `xyzxyz` is typed and the field left | `Create report` is locked | holdout |
| AC-34b | 3 | the country field in the schema settings | `Atlantis` is typed and the field left | the field does not hold `Atlantis` | unit |
| AC-35 | 3 | the extraction profile, `Extractor model` | `my-model` is typed, the field left and the page reloaded | the field holds `my-model` | holdout |
| AC-36 | 3 | draft rules, the first rule in the rule editor | the list under `Then` is opened by keyboard, `Send to an analyst` picked, `Apply`, `Save version`, reload | the rule shows `Send to an analyst` | holdout |
| AC-37 | 3 | draft rules | Space on the switch of the first rule | `aria-checked` is `false` and the bar starts with `1 rule changed` | holdout |
| AC-38 | 4 | a document of the library | the title bar is read | it holds the link `Data Library` and the document's title as `h1`; `Back to Data Library` is nowhere on the page | holdout |
| AC-38b | 4 | an earlier released state | the title bar is read | the links are `Release` and `Earlier states`, in this order | holdout |
| AC-39 | 4 | the page of AC-38 | the link `Data Library` is pressed | `#/library` is open | holdout |
| AC-40 | 4 | 390 x 844, a document whose title is longer than the bar | the page is measured | the bar is 44px high and the page does not scroll sideways | holdout |
| AC-41 | 4 | a new presentation with one Excel file and one image attached | the options are opened | two cards with the kinds `Table` and `Image` | holdout |
| AC-41b | 4 | after AC-41 | the X of the file is pressed and the presentation created | the stored presentation has one entry in `images` and none in `datasets` | holdout |
| AC-42 | 4 | `#/argus`, the finished run of 10 companies | its row is read | a progress bar with `aria-valuenow="100"` and the text `10/10` | holdout |
| AC-43 | 4 | a contact logged for RWE with `Anna Weber` | the People list of its stewardship page is read | the row shows `AW` in an element with `aria-hidden="true"`, before `Anna Weber` | holdout |
| AC-44 | 2 | reduced motion is set | a menu, a window and a message open | their computed animation and transition durations are 0s | holdout |
| AC-45 | 4 | the 14 screens in both themes and the pictures in `docs/superpowers/specs/assets/shadcn-look/` | they are compared for buttons, fields, column heads, menus, windows and the title bar | no difference that this spec does not name | evaluator |

Must not change: tables without a frame (AC-4), toggle bars and tabs (AC-13b), Escape closes a window (AC-20), the question before unsaved work is lost (AC-21, AC-22), the default order of the company list (AC-32), free text in the model field (AC-35), the touch height (AC-8).
