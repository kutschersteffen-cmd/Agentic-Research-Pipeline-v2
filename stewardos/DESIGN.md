---
version: 1.0.0
name: StewardOS
synced_with: Agentic-Research-Pipeline-v2/DESIGN.md
mode: Operate
description: "Linear-style active-ownership & proxy-research workbench sharing ARPv2's Marine (dark, default) and Schneeweiß (light) palettes: one left rail, calm ink on a quiet ground, warm paper cards for verbatim SEC filing excerpts, and amber reserved strictly where a human must act."
---

# StewardOS Design System (Synced with ARPv2)

## Mode & Visual Principles (`impeccable` Operate + `unslop` + `frontend-design` + ARPv2 Target)
- **Box-Free Editorial Workbench:** Zero nested cards, zero rounded KPI boxes, zero bordered containers around tables. Structure comes from a flat canvas (`--arp-ground`), `1px` hairline rules (`--arp-line`), generous spacing, and crisp typography.
- **Inline Stat Strip:** Top-level portfolio metrics sit in a single horizontal baseline strip above a `1px` rule (`**$3,035M** consolidated AUM · **70.4%** engaged · **140** WACI · **3** awaiting you`).
- **One Signal Color (Amber):** `--arp-amber` (`#F0A06E` Marine / `#9A5218` Schneeweiß) appears only as a `6px` dot or quiet text where a human must decide. Once approved, amber clears.
- **Signature Material (Paper Source Excerpts):** Verbatim DEF 14A and 10-K quotes render on warm paper (`--arp-paper`, left border accent, `Source Serif 4`)—the sole surface contrast on the page.

## Palettes (Exact `--arp-*` Token Parity)
| Token | Marine (Default Dark) | Schneeweiß (Light) | Role |
| :--- | :--- | :--- | :--- |
| `--arp-ground` | `#0B0E14` | `#FFFFFF` | Page canvas |
| `--arp-rail` | `#11151D` | `#F2F2F4` | Left navigation rail |
| `--arp-card` | `#131824` | `#F7FAFC` | Panel & card surface |
| `--arp-cardEdge` | `#2A3345` | `#C1D1DE` | Hairline card border |
| `--arp-line` | `#222A38` | `#D5DFE6` | Table & section dividers |
| `--arp-ink` | `#EAF1F7` | `#071426` | Primary text |
| `--arp-ink2` | `#A8B0BD` | `#455B6E` | Secondary text |
| `--arp-ink3` | `#8B94A7` | `#526577` | Metadata & captions |
| `--arp-primary` | `#A9D8E2` | `#071426` | Primary CTA fill |
| `--arp-onPrimary` | `#071426` | `#FFFFFF` | Primary CTA text |
| `--arp-teal` | `#73C4CA` | `#1C5E63` | Active navigation & chart accent |
| `--arp-amber` | `#F0A06E` | `#9A5218` | Human action required / conflict |
| `--arp-green` | `#6FD08C` | `#1B7F31` | Approved / Leading / Stage 4 |
| `--arp-red` | `#F06A7D` | `#C8281E` | Against / Escalated / Rejected |
| `--arp-focus` | `#A9C3EE` | `#1F3A8A` | Keyboard `:focus-visible` ring |
| `--arp-paper` | `#f5f2ea` | `#FFFFFF` | Verbatim SEC filing quote card |

## Typography & Spacing
- **UI & Body:** `Geist, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif` (15px body, 13px floor for labels/badges).
- **Data, Tickers & Rule IDs:** `Geist Mono, ui-monospace, SFMono-Regular, monospace` (`tabular-nums`).
- **Verbatim Filing Quotes:** `Source Serif 4, Georgia, serif` (15px, line-height 1.55).
- **Layout:** Persistent `240px` left rail on desktop collapsing cleanly to a top bar on narrow viewports (`<= 900px`), responsive KPI grid (`repeat(auto-fit, minmax(200px, 1fr))`), and `minmax(0, 1fr)` main panes so content never overflows horizontally.
