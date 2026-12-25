import { configure } from "@testing-library/react";

// findBy*/waitFor give up after 1 s by default. On a loaded CI runner with coverage on, a lazy page's first import can take
// longer than that, so a test that passes alone failed in the full run at ~1.06 s (ContextPanel "a run page sends the run").
configure({ asyncUtilTimeout: 5000 });

// jsdom lays nothing out and has no Range.getBoundingClientRect, which lib/pressedButton.ts reads a label's width from.
if (typeof Range !== "undefined") Range.prototype.getBoundingClientRect ??= () => new DOMRect(0, 0, 40, 16);

// jsdom hides every element with a `popover` attribute and has no showPopover, with which components/ui draws windows, menus and messages.
if (typeof HTMLElement !== "undefined") HTMLElement.prototype.showPopover ??= function show(this: HTMLElement) { this.style.display = "block"; };
