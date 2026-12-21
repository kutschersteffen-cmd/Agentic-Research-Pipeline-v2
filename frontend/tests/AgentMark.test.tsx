// Spec linear-a-brand, slice 1: the flat Orb mark (OrbMark), the agent mark that wraps it and the line icons.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { AgentMark } from "../src/components/AgentMark";
import { LineIcon } from "../src/components/LineIcon";
import { OrbMark } from "../src/components/OrbMark";
import { LINE_ICONS } from "../src/lib/lineIcons";

const attrs = (html: string, name: string) => [...html.matchAll(new RegExp(` ${name}="([^"]*)"`, "g"))].map((m) => m[1]);
const count = (html: string, tag: string) => (html.match(new RegExp(`<${tag}[ />]`, "g")) ?? []).length;

describe("OrbMark", () => {
  it("draws four arcs and a core, with a 2.25 line at 16 px", () => {
    const html = renderToStaticMarkup(<OrbMark size={16} />);
    expect(html).toContain('viewBox="0 0 24 24"');
    expect(count(html, "path")).toBe(4);
    expect(count(html, "circle")).toBe(1);
    expect(html).toContain('r="2.5"');
    expect(attrs(html, "stroke-width")).toEqual(["2.25", "2.25", "2.25", "2.25"]);
    expect(html).toContain('aria-hidden="true"');
  });

  it("while working: class work, core and agent dot in the run colour, line floor 0.75", () => {
    const html = renderToStaticMarkup(<OrbMark size={56} working />);
    expect(html).toMatch(/class="work"/);
    expect(html).toMatch(/r="2.5" fill="var\(--arp-run\)"/);
    expect(html).toMatch(/r="1.9" fill="var\(--arp-run\)"/);
    expect(new Set(attrs(html, "stroke-width"))).toEqual(new Set(["0.75"]));
  });

  it("idle: never the run colour or amber, no agent dot", () => {
    const html = renderToStaticMarkup(<OrbMark size={24} />);
    expect(html).not.toMatch(/--arp-run|amber/);
    expect(html).not.toContain('r="1.9"');
  });
});

describe("AgentMark", () => {
  it("is an image named Agent unless the name is beside it", () => {
    expect(renderToStaticMarkup(<AgentMark size={24} />)).toMatch(/class="agent-mark" viewBox="0 0 24 24" width="24" height="24" role="img" aria-label="Agent"/);
    const named = renderToStaticMarkup(<AgentMark size={24} named />);
    expect(named).toContain('aria-hidden="true"');
    expect(named).not.toContain("role=");
  });
});

describe("LineIcon", () => {
  it("draws the base in ink2, the accent in ink, with the line at 1.5 px on screen", () => {
    const html = renderToStaticMarkup(<LineIcon name="Argus View" size={16} />);
    expect(html).toContain('stroke-width="2.25"');
    expect(html).toMatch(/<path d="M12 16.5V7.5" class="acc" stroke="var\(--arp-ink\)"/);
    expect(html).toContain('stroke="var(--arp-ink2)"');
    expect(renderToStaticMarkup(<LineIcon name="Argus View" size={24} />)).toContain('stroke-width="1.5"');
  });

  it("turns the accent amber only when lit, and always for the Waiting status icon", () => {
    expect(renderToStaticMarkup(<LineIcon name="Inbox" size={16} />)).not.toContain("amber");
    expect(renderToStaticMarkup(<LineIcon name="Inbox" size={16} lit />)).toContain('class="acc" stroke="var(--arp-amber)"');
    expect(renderToStaticMarkup(<LineIcon name="Waiting" size={16} />)).not.toContain("--arp-ink");
  });

  it("fills the Theme icon's half disc with the quiet ink", () => {
    expect(renderToStaticMarkup(<LineIcon name="Theme" size={16} />)).toMatch(/class="acc fl"[^>]*fill="var\(--arp-ink2\)"|fill="var\(--arp-ink2\)"[^>]*class="acc fl"/);
  });

  it("has an icon for every rail, workspace and status name", () => {
    for (const n of ["Argus View", "Theme Lab", "StewardIQ", "Design Studio", "Data Hub", "Home", "Inbox", "Companies", "Portfolios", "Notes & reports", "Search", "Theme", "Account", "Workspace pane", "Panel", "Collapse", "Waiting"]) {
      expect(Object.keys(LINE_ICONS)).toContain(n);
    }
  });
});
