# Argus calibration: log of tries, final check, test against luck

Status: the owner chose the three parts on 2026-12-27; built on the Green Bonds branch, whose calibration agent it extends
Slug: `argus-calibration-memory`
Risk: `risk:normal` (no table, no migration; one new document namespace, `argus_final_checks`)

## Why

The agent did not know which wordings were tried before, counted the values set aside when it chose tools, and took one
percentage point on 20 values as a gain. With 20 values a single lucky one is five points.

## Decisions

1. **Log.** Every dry run is an entry: who, when, the change, what the proposal expected, what came out, whether it was adopted.
   What came out is measured once, when a finished dry run is first read, and never rewritten.
2. **Memory.** A change that was measured as no better or worse is not proposed again. The model that writes wording sees the
   earlier wordings of the same fields with their results.
3. **Test against luck** (`gain.py`). Only values on which the two setups differ count: a one-sided sign test. The limit is
   5 % divided by the number of measured tries since a change was last adopted. The gains must come from two companies or more,
   and no additional wrong value may pass without a person. A person may still adopt; the button then says `Adopt anyway`.
4. **Final check.** Values marked `held_out` are left out of the analysis, the tool comparison, the workbench and the review
   decisions the agent learns from. An analyst opens the check for the newest finished run of the present setup; each opening is
   kept with person, time and setup version. A run is checked once.

Limits: values of one report are not fully independent, so the test is a filter and no proof. Rows of a set-aside company still
show in runs and results, without a verdict.

## Acceptance

| ID | Given / when | Then | Kind |
|---|---|---|---|
| AC-1 | five values newly right in two companies, none lost, first try | `better`, chance 1/32 | unit |
| AC-2 | the same as the second try since the last adoption, or all in one company | `maybe_chance` | unit |
| AC-3 | one more wrong value would pass without a person | `worse` | unit |
| AC-4 | `GET .../tries` after three dry runs, one still running | newest first, with change, result and count; the running one without a result | api |
| AC-5 | the checked values change later | the log does not | api |
| AC-6 | wording that brought nothing | not proposed again; the model's prompt lists it with its result | api |
| AC-7 | `POST .../final-check` without a run of the present setup | 409 | api |
| AC-8 | the check is opened twice for one run | one opening; a viewer gets 403 | api |
| AC-9 | a review decision on a set-aside company | teaches nothing | api |
| AC-10 | Calibration page | `Open final check` asks first; the result shows only after `Open` | evaluator |
| AC-11 | Workbench with a lead that may be luck | says `Could be chance` with the reason, and `Adopt anyway` | evaluator |
