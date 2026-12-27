// Line icons on a 24-unit grid (spec linear-a-brand, slice 1). Geometry from docs/superpowers/specs/assets/linear-a-brand/marks.json:
// `base` is the quiet drawing, `accent` the one element that carries the ink. An element whose last item is `true` is the filled half disc.
export type IconEl = [tag: "path" | "rect" | "circle" | "ellipse", attrs: Record<string, string>, filled?: true];
export interface LineIconDef { base: IconEl[]; accent: IconEl[] }

export const LINE_ICONS = {
  "Argus View": {
    base: [["rect", { x: "2.75", y: "2.75", width: "18.5", height: "18.5", rx: "3" }],
      ["path", { d: "M8 16.5v-3M16 16.5v-5" }]],
    accent: [["path", { d: "M12 16.5V7.5" }]],
  },
  "Theme Lab": {
    base: [["path", { d: "M7 7.5l10 2.5M7 7.5l3 10M17 10l-7 7.5" }],
      ["circle", { cx: "17", cy: "10", r: "2.25" }],
      ["circle", { cx: "10", cy: "17.5", r: "2.25" }]],
    accent: [["circle", { cx: "7", cy: "7.5", r: "2.75" }]],
  },
  "StewardIQ": {
    base: [["path", { d: "M4 12.5l8 4 8-4M4 16.5l8 4 8-4" }]],
    accent: [["path", { d: "M12 4.5l8 4-8 4-8-4z" }]],
  },
  "Design Studio": {
    base: [["rect", { x: "2.75", y: "2.75", width: "7.5", height: "7.5", rx: "2" }],
      ["rect", { x: "2.75", y: "13.75", width: "7.5", height: "7.5", rx: "2" }],
      ["rect", { x: "13.75", y: "13.75", width: "7.5", height: "7.5", rx: "2" }]],
    accent: [["rect", { x: "13.75", y: "2.75", width: "7.5", height: "7.5", rx: "2" }]],
  },
  "Data Hub": {
    base: [["path", { d: "M4.75 6v12c0 1.66 3.25 3 7.25 3s7.25-1.34 7.25-3V6M4.75 12c0 1.66 3.25 3 7.25 3s7.25-1.34 7.25-3" }]],
    accent: [["ellipse", { cx: "12", cy: "6", rx: "7.25", ry: "3" }]],
  },
  "Home": {
    base: [["path", { d: "M3.75 10.5 12 3.75l8.25 6.75v9a1.5 1.5 0 0 1-1.5 1.5H5.25a1.5 1.5 0 0 1-1.5-1.5z" }]],
    accent: [["path", { d: "M9.75 21v-5.25h4.5V21" }]],
  },
  "Inbox": {
    base: [["rect", { x: "3", y: "3.75", width: "18", height: "16.5", rx: "3" }]],
    accent: [["path", { d: "M3 13.5h5l1.5 2.5h5l1.5-2.5h5" }]],
  },
  "Companies": {
    base: [["path", { d: "M5.25 21V4.5A1.5 1.5 0 0 1 6.75 3h6.75a1.5 1.5 0 0 1 1.5 1.5V21M15 9h3.75a1.5 1.5 0 0 1 1.5 1.5V21M3 21h18" }]],
    accent: [["path", { d: "M8.75 7.5h2.75M8.75 11.25h2.75M8.75 15h2.75" }]],
  },
  "Portfolios": {
    base: [["circle", { cx: "12", cy: "12", r: "8.25" }]],
    accent: [["path", { d: "M12 3.75V12h8.25" }]],
  },
  "Agent ARP": {
    base: [["path", { d: "M5.25 3.75h13.5a1.5 1.5 0 0 1 1.5 1.5v9a1.5 1.5 0 0 1-1.5 1.5h-7.5L7 20.25V15.75H5.25a1.5 1.5 0 0 1-1.5-1.5v-9a1.5 1.5 0 0 1 1.5-1.5z" }]],
    accent: [["path", { d: "M8 9h8M8 12.25h5" }]],
  },
  "Search": {
    base: [["circle", { cx: "10.5", cy: "10.5", r: "6.75" }]],
    accent: [["path", { d: "m15.5 15.5 4.75 4.75" }]],
  },
  "Theme": {
    base: [["circle", { cx: "12", cy: "12", r: "8.25" }]],
    accent: [["path", { d: "M12 3.75a8.25 8.25 0 0 1 0 16.5z" }, true]],
  },
  "Panel": {
    base: [["rect", { x: "3", y: "3.75", width: "18", height: "16.5", rx: "3" }]],
    accent: [["path", { d: "M15 3.75v16.5" }]],
  },
  "More": {
    base: [["circle", { cx: "5", cy: "12", r: "0.75" }], ["circle", { cx: "19", cy: "12", r: "0.75" }]],
    accent: [["circle", { cx: "12", cy: "12", r: "0.75" }]],
  },
  "Account": {
    base: [["circle", { cx: "12", cy: "8.25", r: "3.75" }]],
    accent: [["path", { d: "M4.5 20.25c.9-3.6 3.75-5.25 7.5-5.25s6.6 1.65 7.5 5.25" }]],
  },
  "Workspace pane": {
    base: [["rect", { x: "3", y: "3.75", width: "18", height: "16.5", rx: "3" }]],
    accent: [["path", { d: "M9 3.75v16.5" }]],
  },
  "Menu": {
    base: [["path", { d: "M4 6.75h16M4 17.25h16" }]],
    accent: [["path", { d: "M4 12h16" }]],
  },
  "Waiting": {
    base: [],
    accent: [["circle", { cx: "12", cy: "12", r: "8" }],
      ["path", { d: "M12 7.5V12l3 2" }]],
  },
} satisfies Record<string, LineIconDef>;

export type LineIconName = keyof typeof LINE_ICONS;
