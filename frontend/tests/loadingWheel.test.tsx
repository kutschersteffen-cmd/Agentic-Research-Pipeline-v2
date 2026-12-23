import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { WorkButton } from "../src/components/WorkButton";
import { StepList } from "../src/features/agent/StepList";
import { watchPresses } from "../src/lib/pressedButton";

beforeAll(watchPresses);
afterEach(cleanup);

/** jsdom has no layout: every label is 40px wide (tests/setup.ts), the button as wide as `width` says. */
const wide = (width: number) => (el: HTMLElement | null) => { if (el) Object.defineProperty(el, "clientWidth", { value: width }); };
const named = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;

describe("the button a person pressed", () => {
  it("is the only one marked, also where another button is locked by the same request", () => {
    render(<><button ref={wide(68)} style={{ padding: "0 14px" }}><b>Save</b></button><button>Release</button></>);
    fireEvent.click(screen.getByText("Save"));
    expect(named("Save").dataset.pressed).toBe("beside");
    expect(named("Save").style.getPropertyValue("--pressed-left")).toBe("6px");
    fireEvent.click(named("Release"));
    expect(named("Save").dataset.pressed).toBeUndefined();
    expect(named("Release").dataset.pressed).toBeDefined();
  });

  it("stays marked while it works, whatever else is pressed", () => {
    render(<><button aria-busy>Export</button><button>Close</button></>);
    fireEvent.click(named("Export"));
    fireEvent.click(named("Close"));
    expect(named("Export").dataset.pressed).toBeDefined();
  });

  it("has the wheel instead of the label where there is no room beside it", () => {
    render(<button ref={wide(48)} style={{ padding: "0 4px" }}>Go</button>);
    fireEvent.click(named("Go"));
    expect(named("Go").dataset.pressed).toBe("instead");
  });

  it("is not looked for where the click hit no button", () => {
    render(<><button>Save</button><p>Text</p></>);
    fireEvent.click(named("Save"));
    fireEvent.click(screen.getByText("Text"));
    expect(named("Save").dataset.pressed).toBeDefined();
  });
});

describe("WorkButton", () => {
  it("is locked and working until its promise settles", async () => {
    let finish: () => void = () => undefined;
    render(<WorkButton onClick={() => new Promise<void>((resolve) => { finish = resolve; })}>Refresh</WorkButton>);
    fireEvent.click(named("Refresh"));
    expect([named("Refresh").disabled, named("Refresh").getAttribute("aria-busy")]).toEqual([true, "true"]);
    await act(async () => finish());
    expect([named("Refresh").disabled, named("Refresh").getAttribute("aria-busy")]).toEqual([false, "false"]);
  });
});

it("a step ARP works on shows the wheel, a done one does not", () => {
  render(<StepList steps={[{ mark: "ok", text: "Read" }, { mark: "run", text: "Compare" }]} />);
  expect(screen.getByRole("img", { name: "Working" }).className).toContain("loading");
  expect(screen.getByRole("img", { name: "Done" }).getAttribute("class")).not.toContain("loading");
});
