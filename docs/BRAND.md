# ARP brand

Colours, type and components live in [`DESIGN.md`](../DESIGN.md). This file covers the mark only.

## Mark: the flat Orb

Two broken rings and a core, drawn in flat lines (spec `linear-a-brand`, 2026-12-21). It is the small form of the Orb that
stands for ARP's agents. It replaced the Pixel A with its orange apex.

| File | Use |
|------|-----|
| `frontend/src/components/OrbMark.tsx` | The mark in the app, in 16, 24 and 56 px |
| `frontend/src/components/ArpLockup.tsx` | The lockup: the mark and `ARP` in Geist, in 16 and 24 px |
| `frontend/public/favicon.svg` | Favicon, switches with the system theme |
| `docs/superpowers/specs/assets/linear-a-brand/marks.json` | The geometry |

`docs/brand/*.svg` hold the former Pixel A. Don't use them for anything new.

## Rules

- The mark is ink: `--arp-ink` for the outer ring and the core, `--arp-ink2` for the inner ring. No brand colour.
- While an agent works, the core and the agent dot take the run colour and the inner ring turns. The mark is never amber.
- No glow, shadow or gradient. Where it may and may not appear: `DESIGN.md`, "The agent mark".
- Never below 16 px high; keep a clear space of a sixth of its height on all sides.
- On a photo or a coloured ground draw it in one colour, all ink or all white.

## Voice

Plain and exact, like the interface: "Agents propose; people ratify." Say what a run did and what
waits on whom. No hype words.
