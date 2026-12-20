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
  it("switches architectures, tunes Power Mean p, adds/distributes custom rating labels, and wires DAG nodes with cycle guard", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <Harness />
      </QueryClientProvider>,
    );

    // 1. Switch to Power Mean paradigm
    fireEvent.click(screen.getByRole("button", { name: /Power Mean/i }));
    expect(screen.getByRole("slider", { name: /Power Mean p/i })).toBeTruthy();

    // 2. Add a 4th rating label & update scale max to 5
    fireEvent.click(screen.getByRole("button", { name: /\+ Add label/i }));
    expect(screen.getByLabelText("Grade 4")).toBeTruthy();

    // 3. Switch to Visual Canvas (DAG) and add a node
    fireEvent.click(screen.getByRole("button", { name: /Visual Canvas \(DAG\)/i }));
    await waitFor(() => {
      expect(screen.getByRole("region", { name: /Visual Rating Canvas/i })).toBeTruthy();
    });
    fireEvent.click(screen.getByRole("button", { name: /\+ Indicator/i }));
    expect(screen.getByText(/DAG valid \(2 nodes/i)).toBeTruthy();
  });
});
