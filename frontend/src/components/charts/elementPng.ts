/** Draws a part of the page as a picture for a file: on white with the colours of the light theme, whatever theme the screen has. */

const rulesOf = (sheet: CSSStyleSheet): CSSRule[] => {
  try { return Array.from(sheet.cssRules); } catch { return []; } // a sheet of another origin has no readable rules
};
const allRules = () => Array.from(document.styleSheets).flatMap(rulesOf);

/** The tokens of the light theme for a `style`, so that what stands inside looks as on the light theme. */
export function lightTokens(): Record<string, string> {
  const tokens: Record<string, string> = {};
  for (const theme of [":root", ':root[data-theme="light"]']) {
    for (const rule of allRules()) {
      if (!(rule instanceof CSSStyleRule) || !rule.selectorText.split(",").some((s) => s.trim().replaceAll("'", '"') === theme)) continue;
      for (const name of Array.from(rule.style)) if (name.startsWith("--")) tokens[name] = rule.style.getPropertyValue(name);
    }
  }
  return tokens;
}

async function dataUrl(url: string): Promise<string> {
  const blob = await (await fetch(url)).blob();
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

/** The app's text font, embedded: a picture loads nothing from outside. Without it the text would be set wider than it was measured. */
let font: Promise<string> | null = null;
const fontRule = () => (font ??= (async () => {
  const faces = allRules().filter((r): r is CSSFontFaceRule => r instanceof CSSFontFaceRule && /^["']?Geist["']?$/.test(r.style.getPropertyValue("font-family")));
  const rules = await Promise.all(faces.map(async (face) => {
    const [, url] = /url\(["']?([^"')]+)["']?\)/.exec(face.cssText) ?? [];
    return url ? face.cssText.replace(url, await dataUrl(new URL(url, face.parentStyleSheet?.href ?? document.baseURI).href)) : "";
  }));
  return rules.join("\n");
})().catch(() => "")); // the picture is drawn with the fallback font

function load(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("The chart could not be drawn as a picture"));
    image.src = src;
  });
}

/** The export takes pictures up to these sizes. */
const MOST_SIDE = 5900;
const MOST_PIXELS = 15_500_000;

/** The element as a base64 PNG, twice its size; `styles` picks the style rules it needs. Null when the browser cannot draw it. */
export async function elementPng(element: HTMLElement, styles: RegExp): Promise<string | null> {
  const [width, height] = [Math.ceil(element.scrollWidth), Math.ceil(element.scrollHeight)];
  if (!width || !height) return null;
  const css = [await fontRule(), ...allRules().map((r) => r.cssText).filter((text) => styles.test(text))].join("\n").replaceAll("<", "&lt;").replaceAll("&&", "&amp;&amp;");
  const body = new XMLSerializer().serializeToString(element);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"><foreignObject width="100%" height="100%"><div xmlns="http://www.w3.org/1999/xhtml"><style>${css}</style>${body}</div></foreignObject></svg>`;
  try {
    const image = await load(`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`);
    const scale = Math.min(2, MOST_SIDE / width, MOST_SIDE / height, Math.sqrt(MOST_PIXELS / (width * height)));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/png").split(",")[1] ?? null;
  } catch {
    return null;
  }
}
