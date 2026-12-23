/** The room the wheel takes beside the label: 12px and a gap of 4px. */
const WHEEL = 16;

/** Marks the button a person pressed, so that of several buttons locked by one request only that one shows the
 * loading wheel (styles/loading.css). Its look at the press is kept in variables: a locked button turns grey, a
 * working one must not, and the wheel takes its room out of the padding so that the width stays. */
export function markPressed(button: HTMLElement) {
  document.querySelectorAll('button[data-pressed]:not([aria-busy="true"])').forEach((b) => b.removeAttribute("data-pressed"));
  const look = getComputedStyle(button);
  const [left, right] = [parseFloat(look.paddingLeft) || 0, parseFloat(look.paddingRight) || 0];
  const label = document.createRange();
  label.selectNodeContents(button);
  const free = button.clientWidth - label.getBoundingClientRect().width;
  button.dataset.pressed = free >= WHEEL ? "beside" : "instead"; // no room for both: the wheel covers the label
  for (const [name, value] of Object.entries({
    "--pressed-left": `${Math.max(0, left - WHEEL / 2)}px`, "--pressed-right": `${Math.max(0, right - WHEEL / 2)}px`,
    "--pressed-ink": look.color, "--pressed-ground": look.backgroundColor, "--pressed-edge": look.borderColor, "--pressed-line": look.borderStyle,
  })) button.style.setProperty(name, value);
}

/** Marks every pressed button of the app; called once at the start. In the capture phase, before the click locks the button. */
export function watchPresses() {
  document.addEventListener("click", (e) => {
    const button = (e.target as Element).closest("button");
    if (button) markPressed(button);
  }, true);
}
