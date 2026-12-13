# Third-Party Notice

`frontend-design` is a copy of the skill at
[anthropics/skills](https://github.com/anthropics/skills/tree/41bbe19d1a1a7eaab5e7bb9050a417e5c6cffc8f/skills/frontend-design)
(`skills/frontend-design`, commit `41bbe19`, 2026-09-03; checked 2026-12-13 to be the latest commit touching it), Apache License 2.0.
`LICENSE.txt` is unchanged. One local change: the "ARPv2 override" note at the top of `SKILL.md`, so the Marine/Schneeweiß
design system and the owner's design rules win on v2 screens. The license text is in
`LICENSE.txt` next to this file.

It is copied into `.claude/skills/` so that project-thread and factory sessions, which start outside the
repo and never run the plugin hook, can load it as `/frontend-design`.

To update: re-copy `SKILL.md` and `LICENSE.txt` from upstream, put the override note back, and change the commit above.
