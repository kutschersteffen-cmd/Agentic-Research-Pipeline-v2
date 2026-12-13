// Spec orb-drawn, slice 2: the agent mark's geometry (AC-11) and markup (AC-12a to AC-12c).
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { AgentMark } from "../src/components/AgentMark";
import { agentMarkParts, type MarkSize, type PartKind } from "../src/lib/agentMark";

const KINDS: PartKind[] = ["silhouette", "ring-arc", "band", "orbit", "dashed-orbit", "arc", "dashed-circle", "circle", "iris", "core"];
const COUNTS: Record<MarkSize, number[]> = {
  56: [1, 3, 3, 1, 1, 2, 1, 1, 1, 1],
  24: [1, 0, 2, 1, 0, 2, 0, 0, 1, 1],
  16: [1, 0, 1, 1, 0, 0, 0, 1, 0, 1],
};
const STROKE: Record<MarkSize, number> = { 56: 1, 24: 1.2, 16: 1.2 };

describe("agentMarkParts (AC-11)", () => {
  it.each([56, 24, 16] as const)("has the line width and the part counts of the %i px mark", (size) => {
    const { strokePx, parts } = agentMarkParts(size);
    expect(strokePx).toBe(STROKE[size]);
    expect(KINDS.map((k) => parts.filter((p) => p.kind === k).length)).toEqual(COUNTS[size]);
  });
});

describe("AgentMark markup", () => {
  const attrs = (html: string, name: string) => [...html.matchAll(new RegExp(` ${name}="([^"]*)"`, "g"))].map((m) => m[1]);

  it("is an image named Agent with hairline strokes (AC-12a)", () => {
    const html = renderToStaticMarkup(<AgentMark size={24} />);
    expect(html).toMatch(/^<svg class="agent-mark"[^>]* role="img" aria-label="Agent"/);
    const widths = attrs(html, "stroke-width").map(Number);
    expect(widths.length).toBeGreaterThan(0);
    for (const w of widths) expect((w * 24) / 200).toBeLessThanOrEqual(1.2 + 1e-9);
  });

  it("paints only with the orb tokens (AC-12b)", () => {
    const allowed = new Set(["none", "var(--orb-ink)", "var(--orb-hot)", "var(--orb-working)"]);
    for (const working of [false, true]) {
      const html = renderToStaticMarkup(<AgentMark size={56} working={working} />);
      for (const v of [...attrs(html, "stroke"), ...attrs(html, "fill")]) expect(allowed.has(v), v).toBe(true);
    }
  });

  it("turns the core to the working colour and adds class work only while working", () => {
    const idle = renderToStaticMarkup(<AgentMark size={16} />);
    const busy = renderToStaticMarkup(<AgentMark size={16} working />);
    expect(idle).toMatch(/data-part="core"[^>]* fill="var\(--orb-hot\)"/);
    expect(busy).toMatch(/data-part="core"[^>]* fill="var\(--orb-working\)"/);
    expect(idle).not.toMatch(/class="agent-mark work"/);
    expect(busy).toMatch(/class="agent-mark work"/);
  });

  it("hides from screen readers when the agent's name is beside it (AC-12c)", () => {
    const html = renderToStaticMarkup(<AgentMark size={24} named />);
    expect(html).toContain('aria-hidden="true"');
    expect(html).not.toContain("role=");
  });
});
