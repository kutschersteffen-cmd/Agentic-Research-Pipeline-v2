/** Tells screen readers what a decision just did, and tells App to refresh the sidebar counts. */
export function announce(message: string) {
  window.dispatchEvent(new Event("arp:decided"));
  say(message);
}

/** Speaks through the one live region App renders (#announcer). Cleared first so the same text re-announces. */
export function say(message: string) {
  const el = document.getElementById("announcer");
  if (!el) return;
  el.textContent = "";
  requestAnimationFrame(() => (el.textContent = message));
}
