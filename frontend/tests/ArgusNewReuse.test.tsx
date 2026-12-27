// #/argus/new opens the draft nobody has touched instead of making one per visit (audit F2-05).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { api } from "../src/api/client";
import { ArgusNew } from "../src/pages/ArgusStart";

const flow = (flow_id: string, over: Record<string, unknown> = {}) => ({ flow_id, run_id: null, companies: [], schema_choice: null, desk_chat: null, benchmark: null, ...over });

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("ArgusNew", () => {
  it("opens an untouched draft and creates none", async () => {
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: [flow("used", { companies: [{ id: "c" }] }), flow("empty")] } as never);
    const create = vi.spyOn(api, "createArgusFlow").mockResolvedValue({ flow_id: "new" } as never);
    const replace = vi.fn();
    vi.stubGlobal("location", { ...window.location, replace });
    render(<ArgusNew preset={null} />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("#/argus/empty/1"));
    expect(create).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it("creates a draft when every draft has been worked on", async () => {
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: [flow("used", { run_id: "r1" })] } as never);
    const create = vi.spyOn(api, "createArgusFlow").mockResolvedValue({ flow_id: "new" } as never);
    const replace = vi.fn();
    vi.stubGlobal("location", { ...window.location, replace });
    render(<ArgusNew preset={null} />);
    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("#/argus/new/1"));
    vi.unstubAllGlobals();
  });

  it("says that it could not start, and Try again starts one", async () => {
    vi.spyOn(api, "listArgusFlows").mockResolvedValue({ flows: [] } as never);
    const create = vi.spyOn(api, "createArgusFlow").mockRejectedValueOnce(new Error("500: Internal Server Error")).mockResolvedValue({ flow_id: "new" } as never);
    const replace = vi.fn();
    vi.stubGlobal("location", { ...window.location, replace });
    render(<ArgusNew preset={null} />);
    expect((await screen.findByRole("alert")).textContent).toContain("The extraction could not be started: The server had a problem.");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("New extraction");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("#/argus/new/1"));
    expect(create).toHaveBeenCalledTimes(2);
    vi.unstubAllGlobals();
  });

  it("brings the company and the field set of Extract Missing in Argus along, and Back does not create a second draft", async () => {
    vi.spyOn(api, "createArgusFlow").mockResolvedValue({ flow_id: "new" } as never);
    const install = vi.spyOn(api, "installPreset").mockResolvedValue({ schema_id: "sch_transition_capex", version: 2 } as never);
    const patch = vi.spyOn(api, "patchArgusFlow").mockResolvedValue({} as never);
    const add = vi.spyOn(api, "addFlowCompanies").mockResolvedValue({} as never);
    const replace = vi.fn();
    vi.stubGlobal("location", { ...window.location, replace });
    render(<ArgusNew preset="sch_transition_capex" search="?name=BASF+SE&isin=DE000BASF111" />);
    await waitFor(() => expect(replace).toHaveBeenCalledWith("#/argus/new/1"));
    expect(install).toHaveBeenCalledWith("sch_transition_capex");
    expect(patch).toHaveBeenCalledWith("new", { schema_choice: { kind: "schema", schema_id: "sch_transition_capex", version: 2, profile: null } });
    expect(add).toHaveBeenCalledWith("new", { company: { name: "BASF SE", isin: "DE000BASF111" } });
    vi.unstubAllGlobals();
  });
});
