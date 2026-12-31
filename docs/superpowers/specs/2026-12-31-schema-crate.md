# Schema crate: every schema as a card

Status: for approval
Slug: schema-crate
Risk: normal (a page that only reads, one new read-only endpoint, no migration)
Draft: https://claude.ai/artifact/6fe4c7MLA1eKP2LRARZnvr, seen and accepted by the owner on 2026-12-31 (07:20Z: a page in the Schema Workbench).

## Summary

The Schema Workbench gets a fourth side, `Crate`. On the left stands a crate with every schema as a card, on the right a card holder with
five of them: the chosen one in front with its details, four behind it. The page answers three questions at a glance: which schemas are
there, how large are they, and how well are their values checked. It changes nothing; `Open schema` leads to the side `Schemas`.

## Decisions

1. **What is a card.** One card per kind of extraction (`EXTRACTION_KINDS`) and one per schema in the register that no kind reads. A card
   shows the latest version of its schema, as the rest of the Workbench does.
2. **Groups**, in this order, with the owner's names: `Standard schemas` (the 17 kinds of `PRESETS`), `Domain modules` (every other kind),
   `Research & news` (`transition_research`, `news_topic_tags`, `news_controversy`, `news_relevance`), `Rule book & Theme Lab`
   (`transition_rulebook`, `theme_activity_values` and the schemas whose `workspace` in `/schemas/overview` is `R&D Lab`). Every other schema
   that no kind reads, made or copied by a person or published from Design Studio, is in a fifth group, `Own schemas`, whose chip only shows
   when there is one.
3. **The server counts.** `GET /api/extraction/schema-cards` answers a list with all cards, in the order of the page: by group, then in the
   order of `EXTRACTION_KINDS`, then by name. The browser would have to load every schema in full. Each entry has `id` (the schema id, or the
   kind where there is none), `kind`, `schema_id`, `name`, `group` (`standard`, `domain`, `research`, `rulebook`, `own`), `version`,
   `released`, `fields`, `numbers`, `groups`, `level_1`, `level_2`, `level_3`, `with_gaps`. Without a schema in the register everything from
   `version` on is null and the name is the kind in words, without its version: `risk_factors_v1` is `Risk factors`.
4. **What counts as checked.** A field counts once per level. Level 1: it has a limit (`min_value`, `max_value`, `non_negative`) or a list of
   allowed values. Level 2: it holds a rule of level 2 (`rule_level`). Level 3: it is a number with a largest change against the year before,
   or it holds a formula that only leaves a note. A number is a field whose type is in `NUMERIC` (number, amount, percentage).
5. **The address holds the choice**: `#/transition/workbench?list=crate&group=<group>&card=<id>`. Going back from a schema shows the same card.
   When the chosen card is missing, unknown or not among the cards shown, the first card shown is in front.

## The page

- The bar of the Workbench gets `Crate` between `Schemas` and `Taxonomies`. The search `Find a schema` stays in its place and narrows the cards
  by name and technical id. Below it one row of filter chips: `All` and the groups, each with
  its total, which the search does not change.
- **Crate.** Head `Schema crate` and `<n> shown`. The cards stand in a window of fixed height that scrolls by itself. A card shows its group, the
  number of fields, its name, its technical id and three thin bars with numbers: `Limits`, `Across`, `Plausible` (levels 1, 2, 3 as a share of
  the fields). The chosen card has a blue edge. No match: `No match`.
- **Card holder.** Head `Card holder`, `<i> of <n>` and two buttons, `Previous card` and `Next card`; after the last card comes the first. It
  always holds five cards, fewer only when the filter or the search leaves fewer: behind the front card stand the next four in the order of
  the crate, after the last comes the first. The cards behind show name and number of fields; a click brings one to the front. The front card shows group, name, technical id, the numbers of fields, numbers and groups, the three levels
  (`Level 1 · 54 fields`, `Each value alone: limits, allowed choices.`; `Level 2 · …`, `Values against each other: part of, sum of, share of.`;
  `Level 3 · …`, `Plausibility against last year or another source. A note only.`), `Released · v3` or `Draft · v4`, how many fields the
  template still misses (`12 fields have gaps`, amber, only when there are any) and the button `Open schema`.
- A kind whose schema is not in the register has a card without numbers: `Not in the register yet.` The card `Theme activity values` says
  `Theme Lab makes one schema per theme from this list.` Neither has `Open schema`.
- Turning a card moves it in 240 ms; nothing moves under `prefers-reduced-motion`. Below 1000 px the card holder stands above the crate, and
  choosing a card brings the holder into view.

## Differences from the draft

- The orange line "Template texts are drafted by ARP and not yet checked by a person" is not shown: the register does not know who checked a
  text. The gaps of the template stand there instead.
- New: the search, `Open schema`, the state, the group `Own schemas`. The look follows `DESIGN.md` (both palettes, buttons 32 px, no shadow).
- The numbers of the draft were taken from filled schemas that are not in `main` yet; the page shows what the register holds.

## Non-goals

Editing on a card, dragging cards, a card per version, changes to `GET /api/extraction/kinds` or to the side `Schemas`.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | an empty register | `GET /api/extraction/schema-cards` | 31 cards; `group` is 17 times `standard`, then 8 times `domain`, 4 times `research`, 2 times `rulebook`; `version` to `with_gaps` are null; the card of `risk_factors_v1` is named `Risk factors` | unit |
| AC-2 | the preset `sch_company_profile` is installed and released | the same request | its card has `group` `standard`, `released` true, `fields` 2 and the name of the schema | holdout |
| AC-3 | a schema `sch_my_own` with 3 fields: a percentage with `max_value` 10 and `prior_change_max` null, an enum with two allowed values, a number with `le_of` the first and the default `prior_change_max` | the same request | its card has `group` `own`, `kind` null, `fields` 3, `numbers` 2, `level_1` 2, `level_2` 1, `level_3` 1 | holdout |
| AC-4 | version 1 of a schema is released and version 2 is a draft | the same request | its card has `version` 2 and `released` false | holdout |
| AC-5 | a schema with two filled fields and one without `whose` | the same request | `with_gaps` is 1 | holdout |
| AC-6 | a schema made from a theme | the same request | `group` `rulebook` | unit |
| AC-7 | role `analyst`, the Workbench is open | `Crate` | the address has `list=crate`; the first card of the crate is in front; behind it the next four | holdout |
| AC-8 | AC-7 | `Next card` | the second card is in front, `2 of <n>`; its card in the crate has `aria-pressed` true | holdout |
| AC-9 | AC-7 | `Previous card` | the last card is in front, `<n> of <n>`; behind it the first four | unit |
| AC-10 | AC-7 | the chip `Research & news` | `4 shown`, 4 cards in the holder, the first of the group in front; after a reload the same | holdout |
| AC-11 | AC-7 | a card behind is clicked | it is in front and has the focus; the crate has scrolled to its card | unit |
| AC-12 | AC-7, a schema is in the register | it is chosen in the crate, then `Open schema`, then back in the browser | the side `Schemas` shows it; after going back the same card is in front | holdout |
| AC-13 | AC-7 | the search gets a part of one schema's technical id | only its card in the crate, only it in the holder; the numbers on the chips stay | unit |
| AC-14 | AC-7 | the search gets a text nothing has | `No match` and no card holder | unit |
| AC-15 | no schema outside the four groups is in the register | the page is open | there is no chip `Own schemas` | unit |
| AC-16 | a kind with a `schema_id` that is not in the register | its card is in front | `Not in the register yet.`; no `Open schema`, no numbers | unit |
| AC-17 | the card `Theme activity values` | it is in front | `Theme Lab makes one schema per theme from this list.`; no `Open schema`, no numbers | unit |
| AC-18 | a card with `level_1` 54, `version` 4, `released` false, `with_gaps` 1 | it is in front | `Level 1 · 54 fields`, `Draft · v4`, `1 field has gaps`; with `with_gaps` 0 no such line | unit |
| AC-19 | the request fails | the page is open | `The schemas could not be loaded` with the reason, as on the side `Schemas` | unit |
| AC-20 | 1440 x 900 and 390 x 844, both palettes | the page is used | no text is cut off or covered except the names behind (ellipsis); the page does not move sideways; the head and the chips stay where they are | evaluator |
| AC-21 | 390 x 844 | a card is chosen in the crate | the card holder, above the crate, is in view | evaluator |
| AC-22 | the browser asks for reduced motion | `Next card` | the card changes without movement | evaluator |
| AC-23 | the sides `Schemas`, `Taxonomies`, `Template` | each is opened from the bar; on `Schemas` a field name is searched | they show what they show today; the search finds the schema | unit |

Must not change: the sides `Schemas`, `Taxonomies` and `Template`; `GET /api/extraction/kinds` and `GET /api/extraction/schemas/overview`.
