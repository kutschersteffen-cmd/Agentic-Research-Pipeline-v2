import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BLANK_FIELDS, type Scoring } from "../src/lib/frameworks";
import { RatingArchitectHeader } from "../src/pages/transition/frameworks/scoring/RatingArchitectHeader";
import { RatingScaleEditor } from "../src/pages/transition/frameworks/scoring/RatingScaleEditor";
import { CanvasBuilder } from "../src/pages/transition/frameworks/scoring/CanvasBuilder";

vi.mock("../src/lib/referenceLibrary", () => ({
  referenceLibraryApi: {
    listCanvasTemplates: vi.fn().mockResolvedValue({
      templates: [
        {
          id: "tpl_eu_tax_3gate",
          name: "EU Taxonomy 3-Gate Alignment",
          description: "3-gate AND",
          graph: {
            nodes: [
              { id: "n1", kind: "indicator", label: "TSC", x: 30, y: 30, config: {} },
              { id: "n2", kind: "bucket", label: "Aligned", x: 320, y: 30, config: {} },
            ],
            edges: [{ id: "e1", source: "n1", target: "n2", port: "main", weight: 1 }],
          },
        },
      ],
    }),
  },
}));

function Harness() {
  const [scoring, setScoring] = useState<Scoring>({
    ...BLANK_FIELDS.scoring,
    grades: [
      { grade: "A", min: 75, code: "A", color: null, description: null },
      { grade: "B", min: 50, code: "B", color: null, description: null },
      { grade: "C", min: 0, code: "C", color: null, description: null },
    ],
  });
  return (
    <div>
      <RatingArchitectHeader scoring={scoring} change={setScoring} locked={false} />
      <RatingScaleEditor scoring={scoring} change={setScoring} locked={false} />
      {scoring.architecture === "canvas" && (
        <CanvasBuilder
          graph={scoring.canvas_graph ?? { nodes: [], edges: [] }}
          onChange={(canvas_graph) => setScoring({ ...scoring, canvas_graph })}
          locked={false}
        />
      )}
    </div>
  );
}

describe("Rating Architect, Custom Rating Scale & Visual Canvas DAG", () => {
  it("switches architectures, edits custom rating scale, and wires DAG nodes with cycle guard", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <Harness />
      </QueryClientProvider>,
    );

    // 1. No synthesis paradigm is offered; Multi-Pillar shows no "not scored" note
    expect(screen.queryByText(/Synthesis Paradigm/i)).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();

    // 2. Flat Checklist says it cannot be submitted, + mandatory policy cap
    fireEvent.click(screen.getByRole("button", { name: /Flat Checklist/i }));
    expect(screen.getByRole("status").textContent).toBe(
      "Not scored yet: architecture flat. You can save this draft; it cannot be submitted until the live engine supports it.",
    );
    fireEvent.change(screen.getByLabelText(/Mandatory breach policy/i), { target: { value: "cap" } });
    fireEvent.change(screen.getByLabelText(/Mandatory cap/i), { target: { value: "40" } });

    // 3. Staged Maturity + stages & unlock threshold
    fireEvent.click(screen.getByRole("button", { name: /Staged Maturity/i }));
    fireEvent.change(screen.getByLabelText(/Maturity stages/i), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText(/Stage unlock threshold/i), { target: { value: "80" } });

    // 4. Custom Rating Scale bounds, distribute, edit, add, remove
    fireEvent.change(screen.getByLabelText("Scale min"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("Scale max"), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("Scale unit"), { target: { value: "pts" } });
    fireEvent.click(screen.getByRole("button", { name: /Evenly distribute/i }));
    fireEvent.click(screen.getByRole("button", { name: /\+ Add label/i }));
    expect(screen.getByLabelText("Grade 4")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Grade 1"), { target: { value: "Leader" } });
    fireEvent.change(screen.getByLabelText("Minimum of grade Leader"), { target: { value: "4.2" } });
    fireEvent.click(screen.getByRole("button", { name: /Remove grade Tier 4/i }));

    // 5. Switch to Visual Canvas (DAG), load template, auto-layout, edit label, create cycle, remove node
    fireEvent.click(screen.getByRole("button", { name: /Visual Canvas \(DAG\)/i }));
    await waitFor(() => {
      expect(screen.getByRole("region", { name: /Visual Rating Canvas/i })).toBeTruthy();
      expect(screen.getByRole("option", { name: /EU Taxonomy 3-Gate Alignment/i })).toBeTruthy();
    });
    fireEvent.change(screen.getByLabelText(/Load canvas template/i), { target: { value: "tpl_eu_tax_3gate" } });
    expect(screen.getByText(/DAG valid \(2 nodes · 1 edges\)/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Auto-Layout/i }));
    fireEvent.click(screen.getByRole("button", { name: /Aligned/i }));
    fireEvent.change(screen.getByLabelText("Label"), { target: { value: "Aligned Output" } });
    fireEvent.change(screen.getByLabelText(/Connect output to/i), { target: { value: "n1" } });
    fireEvent.change(screen.getByLabelText(/Edge port/i), { target: { value: "cond" } });
    fireEvent.click(screen.getByRole("button", { name: /^Connect$/i }));
    expect(screen.getByRole("alert").textContent).toMatch(/Cycle detected/i);

    fireEvent.click(screen.getByRole("button", { name: /Remove node/i }));
    expect(screen.getByText(/DAG valid \(1 nodes · 0 edges\)/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /\+ Indicator/i }));
    expect(screen.getByText(/DAG valid \(2 nodes · 0 edges\)/i)).toBeTruthy();
  });
});
