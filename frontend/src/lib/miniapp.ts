// Mini-apps (docs/superpowers/specs/2026-11-21-agent-panel-code-mode.md, Phase 5, D14): script-free HTML, cleaned by
// the backend, in `<iframe sandbox="" srcdoc=...>`. Nothing in the frame runs, so it has no fetch, WebRTC or messages.

export const MINIAPP_SANDBOX = "";
export const MINIAPP_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'none'";

const THEME_CSS: Record<"dark" | "light", string> = {
  dark: ":root{color-scheme:dark;background:#08090A;color:#EAF1F7}body{margin:12px;font:13px/1.5 system-ui,-apple-system,sans-serif;background:#08090A;color:#EAF1F7}table{border-collapse:collapse;width:100%}th,td{border-bottom:1px solid #202122;padding:6px 8px;text-align:left}",
  light: ":root{color-scheme:light;background:#ffffff;color:#111827}body{margin:12px;font:13px/1.5 system-ui,-apple-system,sans-serif;background:#ffffff;color:#111827}table{border-collapse:collapse;width:100%}th,td{border-bottom:1px solid #e5e7eb;padding:6px 8px;text-align:left}",
};

/** The frame's `srcdoc`, keeping strict script-free CSP while optionally applying Marine/Schneeweiß theme tokens. */
export const miniappDocument = (html: string, theme?: "dark" | "light"): string =>
  theme
    ? `<!doctype html><meta http-equiv="Content-Security-Policy" content="${MINIAPP_CSP}"><style>${THEME_CSS[theme]}</style><body>${html}</body>`
    : `<!doctype html><meta http-equiv="Content-Security-Policy" content="${MINIAPP_CSP}"><body>${html}</body>`;

/** The exploration's action: it reads `Regenerate mini-app` once one is stored. */
export const miniappAction = (e: { miniapp_html: string | null }): string =>
  e.miniapp_html == null ? "Show as mini-app" : "Regenerate mini-app";
