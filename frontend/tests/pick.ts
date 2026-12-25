import { fireEvent, screen, within } from "@testing-library/react";

const popup = () => screen.findByRole("listbox");
async function press(name: string | RegExp) {
  const option = await within(await popup()).findByRole("option", { name });
  fireEvent.pointerDown(option); // a click counts only when it began on the option
  fireEvent.click(option);
}

/** Types into a `Combobox` or `Suggest`: without an `inputType` the list takes it for autofill and stays closed. */
export function typeIn(field: HTMLElement, value: string) {
  field.focus();
  fireEvent.input(field, { target: { value }, inputType: "insertText" });
}

/** Picks an option of a `Select`: opens it and presses the option. */
export async function pickIn(trigger: HTMLElement, name: string | RegExp) {
  fireEvent.click(trigger);
  await press(name);
}

/** Types and presses the option. */
export async function typeAndPick(field: HTMLElement, text: string, name: string | RegExp = text) {
  typeIn(field, text);
  await press(name);
}
