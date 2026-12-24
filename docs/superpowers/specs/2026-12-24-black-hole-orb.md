# The Orb becomes a black hole: landing page and small mark

Status: Approved. The owner approved it on a decision card (24 Dec 2026, 18:46 UTC); the acceptance table was checked twice with the spec-critic (24 findings, worked in).
Slug: `black-hole-orb`
Risk: `risk:normal` (frontend and docs only; no API, no database).
Size: `M`, two slices, one PR each, in this order. Each PR says `Spec: black-hole-orb` and a `Rows:` line with single ids.
Prototypes: landing https://claude.ai/artifact/PWzMA9EeA1rvHSsBzu835r (colour `Natural`, view `Classic`), mark https://claude.ai/artifact/MTUxT9BKRYq2GteDfEaYL2 (`1 Classic`, colour `Natural`). Reference pictures: `assets/black-hole-orb/landing-states.png` (rest, work, wait; dark above light) and `mark.png` (dark, light; the sizes 56, 24 and 16, the lockup, the tab, at rest and at work). They fix the look; this spec wins where they differ.

## Summary

ARP's flat ring Orb is replaced by a black hole: a black core, a ring of light, a disk of hot matter in front and its light bent over the top.
On the landing page it is a moving picture that shows whether an agent works or something waits for a person. Everywhere else (logo, favicon, Ask ARP) it is a small still drawing traced from the same picture, which moves only while an agent works.

## Decided by the owner (24 Dec 2026)

- A black hole with its event horizon replaces the Orb (15:43 UTC).
- Small mark: `1 Classic` (18:10 UTC). It must be recognisable as the black hole.
- Colours `Natural` for both (card, 18:17 UTC): white and blue on the side that comes towards us, dimmer and redder on the other.
- View on the landing page: `Classic`, the same as the small mark. It is decided with the approval of this spec.

## Non-goals

The other colours, views and the camera flight of the prototype. A choice of look in the settings. A waiting state of the small mark (the app shows it nowhere; the Inbox icon carries that signal). The falling spot after `Approve` (nothing is approved on the landing page). An opening animation (the prototype's `Replay opening`). Changes to the landing page's texts, links, workspaces row or keys. New dependencies.

## Decisions

1. **States of the landing picture.** In this order: `work` when at least one run in `GET /api/runs` has a status in `ACTIVE_STATUSES`; `wait` when `useNeedsYouCount()` is a whole number above 0; `rest`. While no answer has arrived yet, or the first one failed, it counts as "no run" or "nothing waits"; after a failed refresh the last answer stays, as `useRuns` does today. Work wins over waiting.
2. **What each state looks like.** `rest`: matter circles slowly in the natural colours. `work`: 2.6 times faster, blue, three bright clumps spiral in. `wait`: the matter slows to a stop within 3 s, gets dimmer and redder, and one white spot stands in front of the core. A change of state blends; nothing jumps. The first frame shows the full disk.
3. **Drawing code.** `frontend/src/lib/blackHole.ts` is a typed port of `assets/black-hole-orb/blackhole.js`, cut to what this spec needs: palette `natural`, view `classic` (tilt 0.15, roll 0.2, wide 16.4), states `rest`, `work`, `wait`. The ink palette goes with its colours `ink`, `run` and `soft` (in light the core is `--hole-core` in place of `ink * .55`), and so does the opening (`age`). WebGL 1, no library. The mouse, or a finger dragged over the picture, changes the point of view with the reference's numbers (sideways up to 0.7 rad, down 0.5, up 0.3), and it glides back; scrolling the page by touch over the picture still works (`touch-action: pan-y`). The component loads the module with a dynamic `import()`, so it is not in the app's first script.
4. **Component.** `frontend/src/components/BlackHole.tsx` replaces `FlatOrb.tsx` and `lib/flatOrb.ts`, which go with their CSS. It renders `<div class="black-hole" data-state="rest|work|wait" data-draw="live|still" aria-hidden="true">`. It starts as `still`: an `svg`, the 56 px drawing of the small mark, centred, 91.5 % of the box's width and square, overflow visible (so its core has the size and place of the live one). When the module is loaded and has drawn its first frame, a `canvas` that fills the box shows, the `svg` gets `visibility: hidden`, and `data-draw` becomes `live`. The box has its final size from the first paint.
5. **Size.** `aspect-ratio: 1.42`, width 100 % of its column. Above 900 px the landing grid is `minmax(0, 1fr) min(520px, 42vw)` with today's gap. At 900 px and below the picture stands above the `h1`, centred, at most 360 px wide.
6. **When it is still.** `data-draw="still"`, no `canvas`, no animation frame requested: under `prefers-reduced-motion: reduce`; when WebGL is not available or its context is lost (`webglcontextlost`); and when the device is too slow, see 7. In `still` the drawing shows the state by colour only: `work` in the run colour (without the sweep of decision 10: `OrbMark.tsx` also exports its inner drawing with a switch for the sweep, which `BlackHole` uses; the props of `OrbMark` stay as they are), `rest` and `wait` in the natural colours. The words beside it (`Review what waits <n> →`) carry the waiting state.
7. **Cost.** The picture is drawn at most at device pixel ratio 2. The frame time is the difference between two timestamps passed to the `requestAnimationFrame` callback; the first frame after a pause does not count. A smoothed frame time above 26 ms multiplies the resolution by 0.8, never below 0.5. Once at 0.5, if the mean of the next 60 counted frames is above 50 ms (a machine without a graphics card), it switches to `still` until the page is loaded again. At any resolution, three counted frames in a row above 200 ms switch to `still` until the page is loaded again too (on a machine at about 500 ms per frame the page would otherwise not answer for tens of seconds). No frame is drawn while the picture is out of sight or the tab is hidden.
8. **Small mark.** `OrbMark` keeps its name, props (`size` 16 | 24 | 56, `working`, `label`, `className`), box (`viewBox="0 0 24 24"`, square) and accessibility attributes. It draws `assets/black-hole-orb/marks.json`, copied into `frontend/src/lib/blackHoleMark.ts`. Per size the file holds the core (`x`, `y`, `r`), `ring`, `gap` and the outlines `front` (disk and arch) and `under` (lower arc), all with `fill-rule="evenodd"`. From back to front:
   - `path.under`, masked: without a circle of radius `r + ring / 2 + gap`, and without `front` stroked `2 × gap` wide;
   - `circle.core`, radius `r`, filled `var(--hole-core)`;
   - `circle.ring`, radius `r`, no fill, stroke width `ring`, masked: without `front` stroked `2 × gap` wide. The light theme hides it by CSS;
   - `path.front`.

   `path.under`, `circle.ring` and `path.front` share one paint, "the matter" (decisions 9 and 10). Ids of masks and gradients come from `useId`. `AgentMark` and `ArpLockup` need no change; no box in the app changes its size.
9. **Mark colours.** New variables in both theme blocks of `index.css`; no existing `--arp-*` value changes.

   | Variable | Dark | Light |
   |---|---|---|
   | `--hole-1` (left) | `#D9583A` | `#A83C2A` |
   | `--hole-2` | `#F0AE93` | `#CC8468` |
   | `--hole-3` (middle) | `#FFF3EA` | `#8C9BB4` |
   | `--hole-4` | `#CBDAFF` | `#4F80DC` |
   | `--hole-5` (right) | `#9DBDFF` | `#2458C8` |
   | `--hole-core` | `#000000` | `#050A12` |
   | `--hole-sweep` | `#D6E6FF` | `#0B2A80` |

   Idle, the matter is one linear gradient from x = 2 to x = 22 (user space, so it is the same for all three shapes) with these five stops at 0, 25, 50, 75 and 100 %. The landing picture uses the same five colours. The left side is red, not orange, so that it cannot be taken for the amber signal.
10. **Mark at work.** The `svg` gets class `work` and the matter is painted `var(--arp-run)`. Over it lies one `g.sweep`, masked by the same three shapes with the same cut-outs (a `mask`, since a `clipPath` cannot take the ring's stroke; in light the ring is hidden in this mask too): a circle of radius 13 round (`x` + 11, `y`), filled with a radial gradient in `--hole-sweep`, opaque up to 30 % of its radius and transparent at its edge. It turns round (`x`, `y`) once per 2.4 s (CSS, linear). Under reduced motion it does not turn. The idle mark has no `g.sweep` and never moves.
11. **Favicon.** `frontend/public/favicon.svg` is the idle 16 px drawing with the light colours, and the dark ones and the ring by `@media (prefers-color-scheme: dark)`; it contains no script and no animation.
12. **Documents.** `DESIGN.md`: rewrite "The Orb Colour Rule" (natural colours at rest; the whole matter in the run colour only while an agent works; never amber; the soft light round the landing picture is the only glow besides Argus Progress), "The Orb", "The agent mark", the line on glows ("Nothing else glows") and "The Orb, drawn in flat ink lines, stands for the agents"; the rule "Don't animate a drawing while its status is unchanged" gets the exception "except the black hole on the landing page". `docs/BRAND.md`: the mark, its files, its colours, and one colour for print: all ink or all white with the core left black or, on a dark ground, open.

## Slices

1. Small mark, favicon, colours, `DESIGN.md` and `BRAND.md` (decisions 8 to 12).
2. Landing picture (decisions 1 to 7); `FlatOrb.tsx`, `lib/flatOrb.ts` and the `.flat-orb` CSS go.

## Rows and tests this spec supersedes

In `linear-a-brand`: slice 1 retires AC-1, AC-2, AC-3, AC-8, AC-9a, AC-9b and AC-9c (the page they open has no agent mark any more; AC-9 to AC-10b below replace them), AC-11's clause on the lockup, AC-5's clause on stroked elements for the Ask ARP button's mark only, and AC-10's demand on the Orb Colour Rule only as far as AC-12 below differs. Slice 2 retires AC-13's clause `no canvas`, AC-15, AC-16, AC-17, AC-18, AC-21's clause on `svg.flat-orb` and AC-22's words on the Orb. `expressive-ui-orb` AC-30 is retired in slice 1 for the sentences of decision 12 only.

Intended test changes, to be listed in the PRs: slice 1 the `OrbMark` cases in `frontend/tests/AgentMark.test.tsx` and the sentences of decision 12 in `frontend/tests/expressiveOrb.test.ts`; slice 2 the canvas case and the two flat Orb cases in `frontend/tests/Landing.test.tsx`. Each is replaced by a test of the new behaviour, none is only removed.

## Acceptance

Words used below:
- **e2e stack**: `backend/scripts/e2e_stack.sh up`.
- **waits 11 / waits none**: `GET /api/inbox` is answered with `you` holding 11 tasks, or none, by a Playwright route (all other fields as the running app answers them).
- **runs one / runs none**: `GET /api/runs` is answered with one run of status `running`, or with `{"runs": []}`.
- **no WebGL**: an init script makes `HTMLCanvasElement.prototype.getContext` return `null` for `webgl`.
- **steady clock**: an init script wraps `requestAnimationFrame` so that each callback gets a timestamp 16 ms after the one before. It keeps the live picture on in a browser without a graphics card, and counts the frames, since there the picture runs slower than real time.
- **stand-in**: the component test replaces `lib/blackHole.ts` with a drawing that only counts its frames, and drives `requestAnimationFrame` itself.

| ID | Slice | Given | When | Then (observable, exact) | Checked by |
|----|-------|-------|------|--------------------------|------------|
| AC-1 | 1 | `<OrbMark size={s} />` rendered to static markup for `s` = 16, 24 and 56 | Read each `svg` | `viewBox="0 0 24 24"`, `width` and `height` equal `s`, `aria-hidden="true"`; exactly one `circle.core`, whose `r` is 5.57, 4.95 and 4.16 in that order | holdout |
| AC-2 | 1 | The same | Read `path.front` and `path.under` outside `mask` and `clipPath` | Exactly one of each; their `d` equal `front` and `under` of that size in `assets/black-hole-orb/marks.json` | holdout |
| AC-3 | 1 | The same | Read all attributes | None contains `--arp-run`, `--arp-amber` or `--hi`; there is no `g.sweep` | holdout |
| AC-4 | 1 | `<OrbMark size={24} working />` | Read the `svg` | Its class contains `work`; exactly one `g.sweep`, holding one `circle` with `r="13"`; an attribute contains `var(--arp-run)` and none contains `--hole-1` | holdout |
| AC-5 | 1 | `<OrbMark size={24} label="Agent" />` | Read the `svg` | `role="img"` and `aria-label="Agent"`, no `aria-hidden` | holdout |
| AC-6 | 1 | Two `<OrbMark size={16} />` in one page | Read every `id` in both | No `id` occurs twice | holdout |
| AC-7 | 1 | e2e stack, dark, then light | Read the computed `--hole-1` to `--hole-5`, `--hole-core` and `--hole-sweep` on the document element | The values of the table in decision 9, compared without case | holdout |
| AC-8 | 1 | `frontend/public/favicon.svg` | Read it | `viewBox="0 0 24 24"`; it contains `#A83C2A` and, inside `@media (prefers-color-scheme: dark)`, `#D9583A` (compared without case); no `script`, `animate` or `@keyframes` | holdout |
| AC-9 | 1 | e2e stack, a page with the context panel, tab `Ask`, `POST /api/agent/turns/stream` held open by a Playwright route | Submit `hi`, read `.ask-tab-line svg.agent-mark` | Its class contains `work` and its `g.sweep` has computed `animation-duration` `2.4s` | holdout |
| AC-10 | 1 | The same with `prefers-reduced-motion: reduce` | Read every element in it | Each has computed `animation-name` `none` | holdout |
| AC-10b | 1 | As AC-9 | The route answers 500 | Within 2 s the mark's class no longer contains `work` | holdout |
| AC-11 | 1 | e2e stack, 1440 × 960, dark and light | Screenshot the rail at `#/home` and the bar at `#/welcome`, compare with `assets/black-hole-orb/mark.png` | The mark reads as the black hole: black core, matter round it, disk in front; red on the left, blue on the right; the text beside it stands where it stands on `main` | evaluator |
| AC-12 | 1 | `DESIGN.md` | Read "The Orb Colour Rule" | It contains `never amber` and `run colour`, and does not contain `flat lines` | holdout |
| AC-12b | 1 | `docs/BRAND.md` | Read it | It contains `black hole`, and neither `Two broken rings` nor `No glow, shadow or gradient` | holdout |
| AC-13 | 2 | e2e stack, waits none, runs none | Open `#/welcome`, wait 2 s | Exactly one `div.black-hole`, `data-state="rest"`, `aria-hidden="true"`; no `svg.flat-orb` | holdout |
| AC-14 | 2 | e2e stack, waits 11, runs none | The same | `data-state` is `wait` | holdout |
| AC-15 | 2 | e2e stack, waits none, runs one | The same | `data-state` is `work` | holdout |
| AC-16 | 2 | e2e stack, waits 11, runs one | The same | `data-state` is `work` | holdout |
| AC-16b | 2 | e2e stack, waits 11, `GET /api/runs` answered 500 | The same | `data-state` is `wait` | holdout |
| AC-17 | 2 | e2e stack, no WebGL | Open `#/welcome`, wait 2 s | `data-draw="still"`, no `canvas` in `.black-hole`, exactly one visible `svg` in it, and no uncaught page error | holdout |
| AC-18 | 2 | e2e stack, `prefers-reduced-motion: reduce` | Open `#/welcome`, take two screenshots of `.black-hole` 1 s apart | `data-draw="still"`, no `canvas`; the two screenshots are identical | holdout |
| AC-19 | 2 | e2e stack, no WebGL, runs one | Read the `svg` in `.black-hole` | Its class contains `work`, there is no `g.sweep`, and no element in it has a computed `animation-name` other than `none` | holdout |
| AC-20 | 2 | e2e stack, 1440 × 960 | Read the boxes of `.black-hole` and `h1` | `.black-hole` is 520 ± 1 px wide and 366 ± 2 px high; its left edge is right of the `h1`'s right edge | holdout |
| AC-20b | 2 | e2e stack, 920 × 800, waits 11 | Read the boxes of `.landing-copy`, `.black-hole` and the two links of `.landing-actions` | `.landing-copy` and `.black-hole` do not overlap, the two links have the same top ± 1 px, and `document.documentElement.scrollWidth` is at most 920 | holdout |
| AC-21 | 2 | e2e stack, 390 × 844, dark, then light | Open `#/welcome` | `.black-hole` is at most 360 px wide, its bottom is above the `h1`'s top, and `document.documentElement.scrollWidth` is at most 390 | holdout |
| AC-22 | 2 | e2e stack, 1440 × 960 | Record `layout-shift` entries from the start of the load until 4 s after it | No entry has `.black-hole` or a part of it among its sources | holdout |
| AC-23 | 2 | `frontend/package.json` | Compare its dependencies with `main`'s | Equal | holdout |
| AC-23b | 2 | The built frontend (`npm run build`) | Search the scripts that `dist/index.html` names for `gl_FragColor` | Not found there, and found in exactly one other file under `dist/assets` | unit |
| AC-24 | 2 | e2e stack, Chromium with WebGL (software is enough), steady clock, dark and light | Watch each state for 600 drawn frames, compare with `assets/black-hole-orb/landing-states.png` | `data-draw="live"`. `rest` turns slowly in natural colours; `work` is blue and clearly faster, with clumps falling in; `wait` stands still from frame 200 on, with one white spot in front of the core. The three can be told apart without words | evaluator |
| AC-25 | 2 | The same, `rest` | Move the mouse from the left to the right edge of the picture, then off it | The view turns with the mouse and is back within 120 drawn frames; nothing else on the page moves | evaluator |
| AC-26a | 2 | The stand-in at 16 ms per frame | Run 200 frames | `data-draw="live"`, exactly one `canvas`, and the `svg` has `visibility: hidden` | unit |
| AC-26b | 2 | The stand-in at 60 ms per frame | Run 200 frames | `data-draw` changes from `live` to `still` once and stays so; no `canvas` is left | unit |
| AC-26c | 2 | The stand-in, live | The `canvas` fires `webglcontextlost` | `data-draw="still"`, no `canvas` | unit |
| AC-27a | 2 | The stand-in, live, `document.visibilityState` becomes `hidden` for 10 s, then `visible` | Count the frames | None is drawn while hidden; drawing goes on afterwards and `data-draw` stays `live` | unit |
| AC-27b | 2 | The stand-in, live; the `IntersectionObserver` reports the picture out of sight | Count the frames for 1 s | None is drawn | unit |
| AC-28 | 2 | Regression, e2e stack, waits 11, runs none | Open `#/welcome` | The `h1`, the line below it, the links `Open ARP` and `Review what waits 11 →` and the five workspace links have the texts and targets they have on `main` | holdout |
| AC-29 | all | Regression, `index.css` | Read every `--arp-*` declaration in both theme blocks | Each value equals `main`'s | holdout |
| AC-30 | all | Regression | `cd frontend && npm run lint && npx tsc -b && npm test` | Exit 0 | unit |

Must not change: the landing page's texts, links and keys (AC-28), the size of every mark's box (AC-1, AC-11), all existing colours (AC-29), and that amber appears only where a person must act (AC-3, AC-12).
