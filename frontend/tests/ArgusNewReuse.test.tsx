// #/argus/new opens the draft nobody has touched instead of making one per visit (audit F2-05).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, waitFor } from "@testing-library/react";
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
});
