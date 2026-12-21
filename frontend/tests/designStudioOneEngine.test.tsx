import { useState } from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { downloadFile } from "../src/api/client";
import { BLANK_FIELDS, type Framework, type Scoring } from "../src/lib/frameworks";
import { RatifyStep } from "../src/pages/transition/frameworks/RatifyStep";
import { RatingScaleEditor } from "../src/pages/transition/frameworks/scoring/RatingScaleEditor";

vi.mock("../src/api/client", async (orig) => ({ ...(await orig<object>()), downloadFile: vi.fn().mockResolvedValue(undefined) }));

function ScaleHarness() {
  const [scoring, setScoring] = useState<Scoring>({
    ...BLANK_FIELDS.scoring,
    grades: [
      { grade: "A", min: 75 },
      { grade: "B", min: 55 },
      { grade: "C", min: 0 },
    ],
  });
  return <RatingScaleEditor scoring={scoring} change={setScoring} locked={false} />;
}

const me = { user_id: "u1", name: "Analyst", role: "analyst" as const, email: "a@b.com" };
const version = { framework_id: "fw_climate_transition", version: 2, status: "draft", author: "u1", pillars: { regulation: [], technology: [], demand: [], economics: [] } } as unknown as Framework;

describe("Design Studio slice 1", () => {
  beforeEach(() => { cleanup(); vi.clearAllMocks(); });

  it("keeps the rating rows in order while a minimum is typed (OP-11)", () => {
    render(<ScaleHarness />);
    const first = screen.getByLabelText("Minimum of grade A");
    fireEvent.change(first, { target: { value: "8" } });
    expect((screen.getByLabelText("Minimum of grade A") as HTMLInputElement).value).toBe("8");
    fireEvent.change(screen.getByLabelText("Minimum of grade A"), { target: { value: "80" } });
    expect((screen.getByLabelText("Grade 1") as HTMLInputElement).value).toBe("A");
    expect((screen.getByLabelText("Minimum of grade A") as HTMLInputElement).value).toBe("80");
    expect((screen.getByLabelText("Grade 2") as HTMLInputElement).value).toBe("B");
    expect((screen.getByLabelText("Minimum of grade B") as HTMLInputElement).value).toBe("55");
    expect((screen.getByLabelText("Grade 3") as HTMLInputElement).value).toBe("C");
  });

  it("leaves the grade minimums as typed while the scale max is retyped (S6-04)", () => {
    render(<ScaleHarness />);
    fireEvent.change(screen.getByLabelText("Scale max"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Scale max"), { target: { value: "100" } });
    expect((screen.getByLabelText("Minimum of grade A") as HTMLInputElement).value).toBe("75");
    expect((screen.getByLabelText("Minimum of grade B") as HTMLInputElement).value).toBe("55");
  });

  it("edits the rating scale: unit, even spread, an added and a removed label (moved from RatingArchitect.test)", () => {
    render(<ScaleHarness />);
    fireEvent.change(screen.getByLabelText("Scale min"), { target: { value: "1" } });
    fireEvent.change(screen.getByLabelText("Scale max"), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("Scale unit"), { target: { value: "pts" } });
    fireEvent.click(screen.getByRole("button", { name: /Evenly distribute/i }));
    fireEvent.click(screen.getByRole("button", { name: /\+ Add label/i }));
    expect(screen.getByLabelText("Grade 4")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Grade 1"), { target: { value: "Leader" } });
    fireEvent.change(screen.getByLabelText("Minimum of grade Leader"), { target: { value: "4.2" } });
    expect((screen.getByLabelText("Minimum of grade Leader") as HTMLInputElement).value).toBe("4.2");
    fireEvent.click(screen.getByRole("button", { name: /Remove grade Tier 4/i }));
    expect(screen.queryByLabelText("Grade 4")).toBeNull();
  });

  it("says a scale other than 0 to 100 is not scored yet, and stays quiet on 0 to 100", () => {
    const { rerender } = render(<RatingScaleEditor scoring={{ ...BLANK_FIELDS.scoring, scale_config: { min: 0, max: 100, unit: "%" } }} change={() => {}} locked={false} />);
    expect(screen.queryByText(/Not scored yet: rating scale/)).toBeNull();
    rerender(<RatingScaleEditor scoring={{ ...BLANK_FIELDS.scoring, scale_config: { min: 0, max: 10, unit: "%" } }} change={() => {}} locked={false} />);
    expect(screen.getByRole("status").textContent).toContain("Not scored yet: rating scale 0 to 10.");
  });

  it("shows empty ESMA fields as not documented and the readiness as optional (F3-23)", () => {
    render(<RatifyStep fields={BLANK_FIELDS} version={version} me={me} schemaName="s" busy={false} error={null} act={() => {}} locked />);
    for (const label of ["Objective & Scope", "Conflicts of Interest"]) {
      expect(screen.getByLabelText(label).getAttribute("placeholder")).toBe("Not documented");
    }
    expect(screen.getByText(/Optional:/).textContent).toBe("Optional: 0/6 (0%)");
  });

  it("keeps the example sentences as placeholders while a draft is editable", () => {
    render(<RatifyStep fields={BLANK_FIELDS} version={version} me={me} schemaName="s" busy={false} error={null} act={() => {}} set={() => {}} locked={false} />);
    expect(screen.getByLabelText("Objective & Scope").getAttribute("placeholder")).toMatch(/^e\.g\./);
  });

  it("downloads the spec with the bearer token instead of a plain link (F4-08)", async () => {
    render(<RatifyStep fields={BLANK_FIELDS} version={version} me={me} schemaName="s" busy={false} error={null} act={() => {}} locked />);
    fireEvent.click(screen.getByText("Export Spec (.md)"));
    await waitFor(() => expect(downloadFile).toHaveBeenCalledTimes(1));
    const [url, name] = vi.mocked(downloadFile).mock.calls[0];
    expect(url).toContain("/api/design-studio/frameworks/fw_climate_transition/spec.md?version=2");
    expect(name).toBe("fw_climate_transition-spec.md");
  });
});
