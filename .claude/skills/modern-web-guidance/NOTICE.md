# Third-Party Notice

`SKILL.md` is adapted from the `modern-web-guidance` skill of
[GoogleChrome/modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance) (npm package
`modern-web-guidance` 1.0.4, skill version `2026_12_03-43a3eefc`), Apache License 2.0, copyright Google LLC.
The license text is in `LICENSE` next to this file.

Changes made here: the version is pinned to 1.0.4 instead of `@latest`; every command carries
`--telemetry=false` (upstream reports usage to Google by default); the "MANDATORY for all HTML/CSS" trigger
is softened; a note says the repo's `DESIGN.md`, tokens and specs win over the guides; the pnpx/sandbox
notes and the browser-policy discovery section are dropped; the legacy scan runs only on request.

The guides themselves are not copied; `npx` fetches the pinned package. To update: read the new upstream
`SKILL.md`, carry over what changed, and bump the version in both files.
