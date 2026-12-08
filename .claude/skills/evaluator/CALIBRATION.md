# Evaluator calibration

Real rows where a first look said pass and a closer look found the bug. Before the first row, check
each pattern the row touches. Add a case when an evaluator or reviewer misses one that later hurts:
what the first look saw, what found it, and the PR.

| Pattern | First look | What found it | PR |
|---|---|---|---|
| Build-only bugs | the light Orb rendered fine in `vite dev` | the built app (`vite build` + preview): the minifier turned `#ffffff` into `#fff`, which `hexRgb` could not read, so the Orb was a black box | #318 |
| Narrow widths | the Ask ARP card looked right at 1440 px | 390 px: the card's content ran to x = 871 | #230 |
| State after a re-render | filters applied and the graph updated | a remount (a changed `key`) reset the filters to their defaults | #319 |
| State that should not carry over | reject with a reason worked on the first node | selecting the next node showed the first node's reason in its box (the panel had no `key`) | #387 |
| Action then refetch | Resume on a failed run returned 200 | the screen still said `failed` and polling never restarted; the run entry was not refetched | #376 |
| The URL is the state | the next step's board showed | the hash stayed `#/argus/F`, so a reload went back a step | #385 |
| Both themes | cards looked right in Schneeweiß | Marine: the card colours were wrong (`--arp-ghost`) | #379 |
| Every state of a value | the Boards screen showed ratings | the rating tier colours were wrong | #384 |
| Disabled looks disabled | the ghost button looked right | disabled: a `:not()` selector out-ranked the disabled style, so it looked clickable | #390 |
| One breakpoint more | 1440 and 390 passed | 1024 px: a strip overflowed | #378 |

Habits these add to the skill's steps: check in the built app, at 1440, 1024 and 390, in both themes;
after each action reload and read one stored value; switch to a second item and check nothing came along.
