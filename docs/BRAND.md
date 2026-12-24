# ARP brand

Colours, type and components live in [`DESIGN.md`](../DESIGN.md). This file covers the mark only.

## Mark: the black hole

A black core, a ring of light, a disk of hot matter in front and its light bent over the top (spec `black-hole-orb`,
2026-12-24). It is the small form of the Orb that stands for ARP's agents, and it is traced from the same picture as
the live black hole on the landing page. It replaced the flat ring Orb, and that replaced the Pixel A with its orange apex.

| File | Use |
|------|-----|
| `frontend/src/components/OrbMark.tsx` | The mark in the app, in 16, 24 and 56 px |
| `frontend/src/components/ArpLockup.tsx` | The lockup: the mark and `ARP` in Geist, in 16 and 24 px |
| `frontend/public/favicon.svg` | Favicon, idle 16 px drawing, switches with the system theme |
| `frontend/src/lib/blackHoleMark.ts` | The geometry, copied from `docs/superpowers/specs/assets/black-hole-orb/marks.json` |

`docs/brand/*.svg` hold the former Pixel A. Don't use them for anything new.

## Rules

- The matter is one gradient from red on the left through white to blue on the right (`--hole-1` to `--hole-5`); the core is black (`--hole-core`). No other brand colour.
- While an agent works, the whole matter takes the run colour and a soft light sweeps round the core. The mark is never amber.
- The ring of light is left out in the light theme. No shadow; the only glow is the soft light round the live black hole on the landing page. Where it may and may not appear: `DESIGN.md`, "The agent mark".
- Never below 16 px high; keep a clear space of a sixth of its height on all sides.
- On a photo or a coloured ground draw it in one colour for print: all ink or all white, with the core left black or, on a dark ground, open.

## Voice

Plain and exact, like the interface: "Agents propose; people ratify." Say what a run did and what
waits on whom. No hype words.
