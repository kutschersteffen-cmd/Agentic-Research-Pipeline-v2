# Third-Party Notice

`unslop` was created by Damir Sokolovsky ([@heydamir](https://x.com/heydamir)). This folder is a copy of
`skills/unslop` from [heydamir/unslop](https://github.com/heydamir/unslop) (commit `8091f22`, 2026-12-05),
licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the license text is in `LICENSE`
next to this file.

One local change: `disable-model-invocation: true` in the `SKILL.md` front matter, so the skill runs only
when someone types `/unslop` and never replaces impeccable, ui-ux-pro-max or frontend-design on its own.
Where a spec, an agreed canvas or the Marine/Schneeweiß design already fixes the look, that wins.

Copied into `.claude/skills/` because project-thread and factory sessions start outside the repo and never
run the plugin hook. Paid image generation only runs through an image MCP someone connects; don't connect one
for ARPv2 screens.

To update: re-copy the folder from upstream, keep the one front-matter line, and change the commit above.
