# Review checklist

Read from `main`, never from the PR under review. Each line: when the diff does this, check that, and
the PR where it was a real blocker. Check every line whose trigger the diff hits; a hit with no proof
either way goes under `unverified, optional`. Add a line when a blocker reaches review that a line
would have caught; remove one that has not fired in two months.

| When the diff... | Check | From |
|---|---|---|
| cancels or aborts an async job | a pending child ends too (status `cancelled`), not only the running ones | #338 |
| writes state back after a background run | it merges only the fields the run changed into the current row; a save made during the run survives | #343 |
| starts work and marks it running in two steps | a cancel between the two cannot be lost (one transaction or re-check) | #338 |
| adds a CSS selector with `:not()` near a modifier (disabled, ghost, active) | it does not out-rank the modifier; use `:where()` | #390 |
| parses colours or other values the build minifies | short forms (`#fff`) parse; check in `vite build`, not dev | #318 |
| cuts text by tokens | a decode then encode can add tokens; no cut loop re-encodes the whole text each step | #283 |
| builds a prompt from retrieved context | the context passed holds what the answer needs, not only ids or titles | #366 |
| maps reporting dates | period end and fiscal year are different fields | #294 |
| keys a React panel or form | a new item resets inputs (`key`), but a refresh of the same item keeps filters | #387, #319 |
| resumes, retries or restarts a run in the UI | the screen refetches and polling restarts | #376 |
| changes a screen's step or tab | the hash changes with it, so a reload lands on the same step | #385 |
| adds an Alembic revision | `down_revision` is the current head on `main`; one head | #369, #351 |
| changes a request or response model | `openapi.json` and the generated types are in the PR | #287 |
| adds backend lines | the new lines are covered (diff coverage >= 80 % on the combined shards) | #280, #394 |
| adds or changes a state transition | the workflow's state model has a rule for it with an `assert` naming the rule id | state-model-tests |
| implements a spec slice | `Spec:` and `Rows:` lines each on their own line, IDs listed, no ranges | #227, #348 |
