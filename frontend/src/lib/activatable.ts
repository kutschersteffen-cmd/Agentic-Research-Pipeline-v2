import type { KeyboardEvent } from "react";

/** Props that make a non-button element -- a clickable table row -- work from
 * the keyboard: it takes focus, and Enter or Space activates it like a click.
 * No `aria-expanded`: it is not allowed on a row of a plain table (axe aria-conditional-attr); an opened detail row is a row of its own. */
export function activatable(onActivate: () => void) {
  return {
    tabIndex: 0,
    onClick: onActivate,
    onKeyDown: (e: KeyboardEvent) => {
      // Keys typed into a control nested in the row are not row activations.
      if (e.target !== e.currentTarget) return;
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        onActivate();
      }
    },
  };
}
