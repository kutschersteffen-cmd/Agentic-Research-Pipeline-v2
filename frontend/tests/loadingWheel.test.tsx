import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { WorkButton } from "../src/components/WorkButton";
import { Composer } from "../src/features/agent/Composer";
import { StepList } from "../src/features/agent/StepList";
import { watchPresses } from "../src/lib/pressedButton";

beforeAll(watchPresses);
afterEach(cleanup);

/** jsdom has no layout: every label is 40px wide (tests/setup.ts), the button as wide as `width` says. */
const wide = (width: number) => (el: HTMLElement | null) => { if (el) Object.defineProperty(el, "clientWidth", { value: width }); };
const named = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;
/** Presses a button and lets it work, as a page does with `aria-busy`. */
const startWork = (name: string) => {
  fireEvent.click(named(name));
  named(name).setAttribute("aria-busy", "true");
};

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
    render(<><button>Export</button><button>Close</button></>);
    startWork("Export");
    fireEvent.click(named("Close"));
    expect(named("Export").dataset.pressed).toBeDefined();
  });

  it("is not one that is locked by aria-disabled while the first press works", () => {
    render(<><button>Retire A</button><button aria-disabled>Retire B</button></>);
    startWork("Retire A");
    named("Retire B").setAttribute("aria-busy", "true");
    fireEvent.click(named("Retire B"));
    expect(named("Retire A").dataset.pressed).toBeDefined();
    expect(named("Retire B").dataset.pressed).toBeUndefined();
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

describe("a mark ends", () => {
  it("with the work, so that a request started by a key does not turn the button again", async () => {
    const { rerender } = render(<button aria-busy={false}>Undo</button>);
    fireEvent.click(named("Undo"));
    rerender(<button aria-busy>Undo</button>);
    rerender(<button aria-busy={false}>Undo</button>);
    await waitFor(() => expect(named("Undo").dataset.pressed).toBeUndefined());
  });

  it("with the theme, whose colours it kept", async () => {
    render(<button>Save</button>);
    startWork("Save");
    document.documentElement.dataset.theme = "light";
    await waitFor(() => expect(named("Save").dataset.pressed).toBeUndefined());
  });
});

it("Enter in the chat box marks the send button, not the one pressed before", () => {
  const box = { mode: null, onMode: () => {}, onText: () => {}, input: null, readOnly: false, closed: false, sending: false, canSend: true, onSend: () => {} };
  render(<><button>Undo</button><Composer copy={{ label: "Instruction", submit: "Refine", help: "", placeholder: "" }} text="shorter" {...box} /></>);
  expect(screen.getByRole("form", { name: "Chat box" }).dataset.box).toBe("chat"); // DESIGN.md: the frame of a conversation with an agent
  fireEvent.click(named("Undo"));
  fireEvent.keyDown(screen.getByLabelText("Instruction"), { key: "Enter" });
  expect(named("Undo").dataset.pressed).toBeUndefined();
  expect(named("Refine").dataset.pressed).toBeDefined();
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
