# Third-Party Notice

`hallmark` is a copy of the `skills/hallmark` folder of
[Nutlope/hallmark](https://github.com/Nutlope/hallmark) (v2.0.0, commit `04977e1`, 2026-11-11),
MIT license, copyright (c) 2026 Hallmark contributors. The license text is in `LICENSE` next to this file.

One local change: `disable-model-invocation: true` in the `SKILL.md` front matter, so the skill runs only
when someone types `/hallmark` and never replaces impeccable, ui-ux-pro-max or frontend-design on its own.
Where a spec, an agreed canvas or the Marine/Schneeweiß design already fixes the look, that wins.

Copied into `.claude/skills/` because project-thread and factory sessions start outside the repo and never
run the plugin hook. Opt-in image generation (`scripts/imagegen.mjs`) needs `TOGETHER_API_KEY` and calls
api.together.xyz; leave it unset. The browser checks need `puppeteer-core` and Chrome.

To update: re-copy the folder from upstream, keep the one front-matter line, and change the commit above.
