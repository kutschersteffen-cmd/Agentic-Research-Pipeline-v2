/** The room the wheel takes beside the label: 12px and a gap of 4px. */
const WHEEL = 16;

/** Marks the button a person pressed, so that of several buttons locked by one request only that one shows the
 * loading wheel (styles/loading.css). Its look at the press is kept in variables: a locked button turns grey, a
 * working one must not, and the wheel takes its room out of the padding so that the width stays.
 * Only a real click marks a button by itself: work started by a key or from a menu item has to call this. */
export function markPressed(button: HTMLElement) {
  unmark('button[data-pressed]:not([aria-busy="true"])');
  const look = getComputedStyle(button);
  const [left, right] = [parseFloat(look.paddingLeft) || 0, parseFloat(look.paddingRight) || 0];
  const label = document.createRange();
  label.selectNodeContents(button);
  const free = button.clientWidth - label.getBoundingClientRect().width;
  const width = button.getBoundingClientRect().width / (parseFloat(look.scale) || 1); // a held button is shown a little smaller (index.css)
  button.dataset.pressed = free >= WHEEL ? "beside" : "instead"; // no room for both: the wheel covers the label
  for (const [name, value] of Object.entries({
    "--pressed-width": `${width}px`, "--pressed-gap": `${parseFloat(look.columnGap) || 0}px`,
    "--pressed-left": `${Math.max(0, left - WHEEL / 2)}px`, "--pressed-right": `${Math.max(0, right - WHEEL / 2)}px`,
    "--pressed-ink": look.color, "--pressed-ground": look.backgroundColor, "--pressed-edge": look.borderColor, "--pressed-line": look.borderStyle,
  })) button.style.setProperty(name, value);
}

const unmark = (which: string) => document.querySelectorAll(which).forEach((b) => b.removeAttribute("data-pressed"));

/** Marks every pressed button of the app; called once at the start. In the capture phase, before the click locks the button. */
export function watchPresses() {
  document.addEventListener("click", (e) => {
    const button = (e.target as Element).closest("button");
    if (button && button.getAttribute("aria-busy") !== "true") markPressed(button); // one that is locked by aria-disabled still takes clicks
  }, true);
  new MutationObserver((changes) => {
    // Another theme: the colours kept at the press no longer fit, so a button at work is only locked from here on.
    if (changes.some((c) => c.attributeName === "data-theme")) unmark("button[data-pressed]");
    // The work is done: the next request, perhaps started by a key, must not turn this button again.
    for (const { target, attributeName, oldValue } of changes) {
      const button = target as HTMLElement;
      if (attributeName === "aria-busy" && oldValue === "true" && button.getAttribute("aria-busy") !== "true") button.removeAttribute("data-pressed");
    }
  }).observe(document.documentElement, { attributes: true, attributeOldValue: true, attributeFilter: ["aria-busy", "data-theme"], subtree: true });
}
