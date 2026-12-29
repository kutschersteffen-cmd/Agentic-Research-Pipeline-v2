import { fireEvent, screen } from "@testing-library/react";

/** Presses a `HoldButton` the way a screen reader does, which cannot hold: once, and once more to confirm. The hold itself is tested in
 * holdButton.test.tsx. `name` is what the button does (`Release`), not what it says (`Hold to release`). */
export const holdName = (name: string) => `Hold to ${name.charAt(0).toLowerCase()}${name.slice(1)}`;
export function hold(button: HTMLElement) {
  fireEvent.click(button);
  fireEvent.click(button);
}
export const holdOn = async (name: string) => hold(await screen.findByRole("button", { name: holdName(name) }));
