// The portfolio opened last in this browser tab: `Portfolio Analytics` in the left pane goes back to it.
const KEY = "arp.portfolio";

export function rememberPortfolio(portfolioId: string) {
  try {
    sessionStorage.setItem(KEY, portfolioId);
  } catch {
    /* storage blocked: the link opens the largest portfolio */
  }
}

export function lastPortfolio(): string | null {
  try {
    return sessionStorage.getItem(KEY);
  } catch {
    return null;
  }
}
