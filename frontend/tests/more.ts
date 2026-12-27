import { fireEvent, screen, within } from "@testing-library/react";

/** More on the rail: everything that is not a workspace. */
export const moreButton = () => screen.getByRole("button", { name: /^More/ });

/** Opens More, unless it is open, and gives its list. */
export function openMore() {
  if (moreButton().getAttribute("aria-expanded") !== "true") fireEvent.click(moreButton());
  return screen.getByRole("group", { name: "More" });
}

export const inMore = (name: string) => within(openMore()).getByRole("button", { name });
