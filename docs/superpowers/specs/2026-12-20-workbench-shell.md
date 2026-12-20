# WorkbenchShell: one shell for Argus, Theme Lab and Design Studio

**Status:** Approved (self-approved after spec-critic under the owner's 2026-12-20 17:48 rule; D1 and D2 decided by the owner 2026-12-20 17:58)
**Slug:** `workbench-shell`
**Risk:** `risk:normal` (frontend only, no API, no DDL)
**Size:** `L`, 4 slices, one PR each, off `main` (slice 4 only after the Design Studio PRs #685, #686, #689, #698 are on `main`)
**Source:** audit 2026-12-20, bundle H13: F3-11, F3-06, F3-10, F3-12, F3-16, F3-17, F2-06 = F3-18, F2-12, F2-13, F3-13.
**Not in scope:** PR #631 (parked); Projects (removed in v2, its layout spec comes separately and may reuse `WorkbenchShell`; nothing Projects-specific is built here); any change to the data a screen shows.

## 1. Problem

"One shell" is three. The app (`index.css`, `ListPane`, `ContextPanel`), Argus (`.ag-pd` in `argusMeridian.css`) and Theme Lab (`.tl-pd` in `themeLabProposalD.css`) each define their own palette (the Argus and Theme Lab files redefine `--arp-*` or add 39 `--pd-*` variables and about 120 hex literals), corner radius (4/6 px vs 2 px), pane widths (228/340 vs 224/316 vs 228/none), breakpoints (1101, 1199/759, 1180/780), left pane component, right pane component and resizer (mouse-only `ag-resizer`, none, keyboard-operable `PaneGrip`). Design Studio is still on the old shell. Theme Lab runs on four shells (`#/rdLab`, `#/rdLab/research`, `#/rdLab/new`, `#/rdLab/match`). Five places start a new theme. At 390 px Argus and Theme Lab stack the whole left pane above the page.

## 2. Decisions already made (do not reopen)

- Marine (dark) and Schneeweiß (light) for the whole app (Steffen 2026-12-06).
- Left panel holds the workspace's screens; the right panel holds only what belongs to the current screen and is closed until a pick; it pushes the page, never overlays above 1101 px (2026-12-15, PR 725).
- No cards or framed panes; plain 1 px lines; boxes only for a decision (amber), a live agent (blue) and chat. Progress is the dot stepper, never bar or tab-style steps. Name each thing once per screen (2026-12-14).
- One "New theme" button; promote and copy are start options inside its first step (2026-12-14 21:54Z).

## 3. Design

**3.1 One component.** `frontend/src/components/workbench/WorkbenchShell.tsx` renders the left pane, the main area and the right pane inside the existing app shell (the `Rail` stays as is). A workspace passes `leftPane` and `rightPane`. The left pane is `ArgusMeridianLeftPane` for Argus, `ThemeLabLeftPane` for Theme Lab (both keep their content, restyled with the shared tokens) and `ListPane`/`FlowStepList` for Design Studio (`transitionIntel`, rendered by `WorkbenchOverview`/`WorkspacePage`). The right pane is the app `ContextPanel` for all three: its tabs come from the screen's `useContextSelection` (PR 725 rules: closed until a pick, pushes the page from 1101 px). `ArgusMeridianRightPane` and `ThemeLabRightPane` content moves into `useContextSelection` panes of the screens that use them (Argus: Glasbox only; Theme Lab: Summary, Node, Source, Audit), then both files are deleted.

**3.2 One token set.** `--arp-*` from `index.css` only. Inside `.ag-pd` and `.tl-pd` no `color`, `background*`, `border-radius`, `font*`, `--arp-*` or `--pd-*` declaration remains (layout declarations stay); the 74 `--pd-*` declarations in `themeLabProposalD.css` and the `--arp-*` redefinitions in `argusMeridian.css` are removed and uses point at the `--arp-*` token with the same meaning. Controls (`button, input, select, textarea`) have a 4 px radius. Text and muted text tokens reach 4.5:1 against the ground and panel colours in Marine and Schneeweiß.

**3.3 One set of widths and breakpoints.** Left pane 228 px. Right pane 340 px by default, 280 to 560 px by drag or keyboard. Docked (pushes the page) at 1101 px and above (`PANEL_DOCKED` in `lib/contextPanel.ts`), overlay below. At 759 px and below every workspace uses the existing `data-phone` switch: on the workspace root route (`#/argus`, `#/rdLab`, `#/transitionIntel`) the left pane is the screen (`data-phone="list"`), on every other route the page is (`data-phone="page"`) and the pane is reached through the rail's "Workspace pane" button; the left pane never stacks above a page. Argus and Theme Lab drop their own 1199/759 and 1180/780 breakpoints.

**3.4 One resizer.** Move `PaneGrip` from `App.tsx` to `components/workbench/PaneGrip.tsx` and use it for the right pane of Argus, Theme Lab and Design Studio. It renders `role="separator"` with `aria-orientation="vertical"` and `aria-valuenow/min/max`; ArrowLeft makes a right pane 16 px wider and ArrowRight 16 px narrower; Home sets the minimum, End the maximum; double click resets to the default; the width is stored in `localStorage` under `arp.pane.<workspace>.right`. `ag-resizer` is deleted.

**3.5 Theme Lab on the workbench.** Screen and step live in the URL: `#/rdLab` (overview), `#/rdLab/builder/<1-4>`, `#/rdLab/research/<step>`, `#/rdLab/glasbox`, `#/rdLab/review`, `#/rdLab/portfolio` (the `WorkbenchScreen` ids). Today's `#/rdLab/research` page (`ThemeLabResearch`, #680) is replaced by the workbench Research screen at the same path. New theme starts in exactly one place, the workbench "New theme" button, which opens `#/rdLab/new` (`ThemeNew`, kept, restyled to the dot stepper); the other four starts go: `#/taxonomy/new` redirects to `#/rdLab/new`, the "New theme" form card in `ThemeDossiers` (`#/themes`) is replaced by a link to `#/rdLab/new`, the "1. Define the theme" box on `#/rdLab/match` is replaced by a theme picker, and the Theme Lab header keeps only the button. `#/rdLab/match/<run>`, `/review` and `/results` keep their paths. Glasbox, step 3 and Review show tables and plain lines: no `.card`, no stage tile, no bordered `fieldset`.

**3.6 Design Studio on the shell (slice 4).** Framework steps are a dot stepper in the left pane (`FlowStepList`/`DotStepper`), the Reference Library inspector and the What-If preview are right-pane tabs, the breadcrumb names "Design Studio" once, and "Rating Architecture / Synthesis Paradigm" (`RatingArchitectHeader`) is shown on the framework step 4 only, with `#/transition/scorecard` linking to it.

**3.7 One top bar.** The workspace name shows once across top bar and left pane in Argus and Theme Lab. The Theme Lab header has exactly: Jump to, New theme, Ask about Theme Lab, and one Save/Publish menu button.

## 4. Slices

1. Tokens, widths, `PaneGrip` (3.2, 3.3 widths, 3.4) in Argus and Theme Lab.
2. `WorkbenchShell`, right panes through `ContextPanel`, phone switch, top bar (3.1, 3.3 phone, 3.7).
3. Theme Lab routes and screens (3.5).
4. Design Studio (3.6), after the Design Studio PRs are on `main`.

Slices 1 and 2 touch `lib/contextPanel.ts` and `App.tsx` and start after PR 725 and the other open PRs on those two files (H1 "Fix crash screens and panel hook", H12 "Speed up Argus for rollout scale") have merged.

## 5. Decisions taken by the owner (2026-12-20 17:58, cards)

- D1: the 196 px labelled rail stays (it already collapses to icons while the panel is open below 1400 px).
- D2: the per-workspace "Done when" box leaves the left pane and is shown once on the workspace's overview screen.

## Acceptance

All rows run against the app started by `backend/scripts/e2e_stack.sh up` with the demo pack. Theme is set with `localStorage["arp.theme"]` = `dark` (Marine) or `light` (Schneeweiß). Viewport 1440×900 unless stated.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | dark; `#/argus`, `#/rdLab`, `#/transitionIntel` | `background-color` of `.app-shell`'s left pane element and of `main` is read in each | the left-pane value is identical in the three workspaces and the `main` value is identical in the three | holdout |
| AC-2 | `argusMeridian.css` and `themeLabProposalD.css` | every rule of both is scanned | none declares an `--arp-*` or `--pd-*` token, and none names a colour literal (hex, `rgb()`, `hsl()`), a px `border-radius` or a font family (colours, radii and fonts come from the shared tokens) | unit |
| AC-3 | dark and light | computed `color` of body text and of `.muted` text is compared to the `background-color` of `main` on `#/argus`, `#/rdLab`, `#/transitionIntel` | WCAG contrast ≥ 4.5 in every one of the 12 combinations | holdout |
| AC-4 | `#/argus`, `#/rdLab`, `#/transitionIntel` | `border-radius` of every visible `button, input, select, textarea` is read | 4 px | holdout |
| AC-5 | the three workspaces | the width of the left pane element is measured | 228 px ±1 in each | holdout |
| AC-6 | `#/argus/runs`, first run row clicked | the right pane width is measured | 340 px ±1 | holdout |
| AC-7 | AC-6's right pane, grip focused | ArrowLeft is pressed once | pane width is 356 px ±1 | holdout |
| AC-8 | AC-7 state | `aria-valuenow` of the grip is read | equals the pane width in px | holdout |
| AC-9 | AC-7 state | the page is reloaded and the same run row clicked | pane width is 356 px ±1 | holdout |
| AC-10 | AC-7 state | the grip is double-clicked | pane width is 340 px ±1 | holdout |
| AC-11 | the grip | its attributes are read | `role="separator"`, `aria-orientation="vertical"`, `aria-valuemin="280"`, `aria-valuemax="560"` | holdout |
| AC-12 | the grip focused | End, then Home are pressed | width 560 px after End, 280 px after Home | holdout |
| AC-13 | Theme Lab, a node picked on step 2 of the builder, and Design Studio with an item picked | the grip is focused and ArrowLeft pressed once | each pane is 16 px wider than before | holdout |
| AC-14 | the repo | searched for `ag-resizer`, `ArgusMeridianRightPane`, `ThemeLabRightPane`, `ThemeLabResearch` | no file in `frontend/src` or `frontend/tests` mentions them | unit |
| AC-15 | 390×844, `#/argus/runs` | the page loads | `data-phone="page"` on the app shell; the first h1 has `top` ≤ 200 px | holdout |
| AC-16 | AC-15 | the button named "Workspace pane" is pressed | the Argus left pane is visible and `main` is hidden | holdout |
| AC-17 | 390×844, `#/argus`, `#/rdLab`, `#/transitionIntel` | each loads | `data-phone="list"` and the left pane is the first visible block | holdout |
| AC-18 | 1101×900, a run picked on `#/argus/runs` | the right pane and `main` are measured | pane `left` equals `main` right edge ±1 | holdout |
| AC-19 | 1100×900, same pick | the right pane is read | its computed `position` is `fixed` | holdout |
| AC-20 | `#/argus/runs`, nothing picked, 1440 px | the DOM is read | no right pane element exists | holdout |
| AC-21 | `#/rdLab` | "Builder" is opened, step 2 reached, the page reloaded | the hash is `#/rdLab/builder/2` before and after and step 2 is shown | holdout |
| AC-22 | AC-21, then Back | Back is pressed | the hash is `#/rdLab/builder/1` | holdout |
| AC-23 | `#/rdLab/research` | it loads | the `.tl-pd` shell is present and no `.card` element exists | holdout |
| AC-24 | `#/taxonomy/new` | it loads | the hash becomes `#/rdLab/new` | holdout |
| AC-25 | `#/themes` | it loads | no form with a theme-name input; a link named "New theme" has `href="#/rdLab/new"` | holdout |
| AC-26 | `#/rdLab/match` | it loads | no heading "1. Define the theme"; a theme picker (a `select` named "Theme") is present | holdout |
| AC-27 | `#/rdLab` | buttons named "New theme" are counted | exactly 1, and pressing it sets the hash to `#/rdLab/new` | holdout |
| AC-28 | `#/rdLab/new` | the first step is read | three options named "New", "Promote candidate", "Copy existing" | holdout |
| AC-29 | `#/rdLab/new`, "Promote candidate", a candidate chosen, step 2 reached, page reloaded | it loads again | the hash is the same and step 2 is shown (journey row) | holdout |
| AC-30 | Theme Lab Glasbox, builder step 3, Review | each is opened | no element with class `card` or `stage-tile`, no `fieldset` with a border | holdout |
| AC-31 | `#/rdLab` | the header's buttons are listed | exactly "Jump to… ⌘K", "New theme", "Ask about Theme Lab", one menu button named "Save / Publish" | holdout |
| AC-32 | `#/rdLab` and `#/argus` | elements in the top bar and left pane whose own text is the workspace name are counted | exactly 1 for "Theme Lab", exactly 1 for "Argus View" | holdout |
| AC-33 | the Design Studio PRs are on `main`; a framework with 5 steps, step 2 open | the left pane is read | a vertical dot stepper of 5 items, item 2 has `aria-current="step"`; the page has no numbered step list | holdout |
| AC-34 | Reference Library, an item picked | the right pane tabs are read | a tab named "Inspector" exists; the page has no inspector column | holdout |
| AC-35 | Design Studio pages | the breadcrumb is read | "Design Studio" appears once | holdout |
| AC-36 | framework step 4 and `#/transition/scorecard` | both load | "Rating Architecture" is a heading on step 4 only; the scorecard page has a link to it | holdout |
| AC-37 | demo pack | the rail is read | labels Home, Inbox, Companies, Portfolios, Notes & reports, Argus View, Theme Lab, StewardIQ, Design Studio, Data Hub; Inbox shows its count | holdout |
| AC-38 | demo pack | `#/argus`, `#/argus/new`, `#/argus/runs`, `#/argus/glasbox`, `#/argus/review`, `#/rdLab/match`, `#/rdLab/new` load | none shows "This screen stopped working"; each hash is unchanged after load | holdout |
| AC-39 | a Theme Lab draft with a saved decision | slice 3 is deployed and the draft reopened | the decision is shown as before | holdout |

Must not change: the 1101 px docking and closed-until-a-pick rule (AC-18 to AC-20), the Argus routes (AC-38), the rail (AC-37), stored Theme Lab data (AC-39).

Supersedes: research-workbench AC-49 (list pane themes/candidates, already narrowed by PR 725) and the pane-width, palette and breakpoint rows of theme-lab-unified (spec `2026-12-19-theme-lab-workbench.md`: 224/344 px, `--pd-*`, 1180/780); the test-writer retires them in the slice 1 holdout PR, listing the exact IDs it finds.
