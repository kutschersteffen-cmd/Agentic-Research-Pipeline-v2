// The two lists to pick from (spec shadcn-look, decision 6).
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Combobox } from "../src/components/ui/Combobox";
import { Select, type Option } from "../src/components/ui/Select";
import { pickIn, typeAndPick, typeIn } from "./pick";

afterEach(cleanup);

describe("Select", () => {
  it("lists its options under their headings and picks one", async () => {
    const picked = vi.fn();
    render(<label>Then<Select value="a" onChange={picked} options={[{ value: "a", label: "Any" }, { value: "b", label: "Bern", group: "Cities" }, { value: "c", label: "Chur", group: "Cities", disabled: true }]} /></label>);
    const trigger = screen.getByRole("combobox", { name: "Then" });
    expect(trigger.textContent).toBe("Any");
    await pickIn(trigger, "Bern");
    expect(picked).toHaveBeenCalledWith("b");
  });
});

describe("Combobox", () => {
  const CITIES: Option[] = ["Bern", "Berlin", "Chur"].map((label) => ({ value: label.toLowerCase(), label }));
  function Host({ onSend }: { onSend: () => void }) {
    const [city, setCity] = useState<Option | null>(null);
    return <form onSubmit={(e) => { e.preventDefault(); onSend(); }}><Combobox name="City" options={CITIES} value={city} onChange={setCity} /><output>{city?.value ?? "none"}</output><button>Send</button></form>;
  }
  const field = () => screen.getByRole("combobox", { name: "City" }) as HTMLInputElement;

  it("shows what matches, takes one, and clears it again", async () => {
    render(<Host onSend={() => {}} />);
    typeIn(field(), "ber");
    await waitFor(() => expect(within(screen.getByRole("listbox")).getAllByRole("option").map((o) => o.textContent)).toEqual(["Bern", "Berlin"]));
    await typeAndPick(field(), "berl", "Berlin");
    expect([field().value, screen.getByRole("status").textContent]).toEqual(["Berlin", "berlin"]);
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect([field().value, screen.getByRole("status").textContent]).toEqual(["", "none"]);
  });

  it("drops a text that is no option when it is left, and keeps a name typed in full", async () => {
    render(<Host onSend={() => {}} />);
    const leaveWith = (value: string) => { typeIn(field(), value); fireEvent.blur(field(), { relatedTarget: screen.getByText("Send") }); };
    leaveWith("Atlantis");
    await waitFor(() => expect(field().value).toBe(""));
    leaveWith("chur");
    await waitFor(() => expect([field().value, screen.getByRole("status").textContent]).toEqual(["Chur", "chur"]));
  });

  it("does not send the form with a text that is no option", () => {
    const sent = vi.fn();
    render(<Host onSend={sent} />);
    typeIn(field(), "Atlantis");
    expect(fireEvent.keyDown(field(), { key: "Enter" })).toBe(false); // prevented, so the browser sends nothing
    expect(sent).not.toHaveBeenCalled();
    expect(field().value).toBe("Atlantis"); // and the text is still there to correct
  });

  it("chooses nothing while another text is typed over the picked one", async () => {
    render(<Host onSend={() => {}} />);
    await typeAndPick(field(), "bern", "Bern");
    expect(screen.getByRole("status").textContent).toBe("bern");
    typeIn(field(), "Chu");
    expect([field().value, screen.getByRole("status").textContent]).toEqual(["Chu", ""]);
  });

  it("keeps the picked one when Escape is pressed with the list closed", async () => {
    render(<Host onSend={() => {}} />);
    await typeAndPick(field(), "bern", "Bern");
    await waitFor(() => expect(field().getAttribute("aria-expanded")).toBe("false"));
    fireEvent.keyDown(field(), { key: "Escape" });
    expect([field().value, screen.getByRole("status").textContent]).toEqual(["Bern", "bern"]);
  });

  it("takes a name typed in full although the answer comes after the field was left", async () => {
    const picked = vi.fn();
    const list = (options: Option[], searching: boolean) => <Combobox name="City" options={options} value={null} onChange={picked} onType={() => {}} searching={searching} />;
    const { rerender } = render(list([], true));
    typeIn(field(), "bern");
    fireEvent.blur(field());
    expect([field().value, picked.mock.calls.length]).toEqual(["bern", 0]);
    rerender(list(CITIES, false));
    await waitFor(() => expect(picked).toHaveBeenCalledWith(CITIES[0]));
  });
});
