// How the Portfolios workspace writes its figures. A missing figure is a dash, never a zero.
const digits = (n: number) => new Intl.NumberFormat("en-US", { minimumFractionDigits: n, maximumFractionDigits: n });
const [WHOLE, ONE, TWO] = [digits(0), digits(1), digits(2)];

type Figure = number | null | undefined;
const orDash = (write: (value: number) => string) => (value: Figure) => (value == null ? "–" : write(value));

/** Always in millions, so that portfolios compare at a glance: `EUR 160.0m`. */
export const formatVolume = orDash((eur) => `EUR ${ONE.format(eur / 1_000_000)}m`);
export const formatTonnes = orDash((tonnes) => `${WHOLE.format(tonnes)} t`);
export const formatScore = orDash((score) => TWO.format(score));
export const formatIntensity = orDash((tonnesPerEurM) => ONE.format(tonnesPerEurM));
export const formatCount = orDash((count) => WHOLE.format(count));
/** A share of 1 as `31.3%`. */
export const formatShare = orDash((share) => `${ONE.format(share * 100)}%`);
/** The distance of two shares, in percentage points. */
export const formatPoints = orDash((share) => `${ONE.format(share * 100)} pp`);
/** `a` minus `b` with its sign, for example `+22.5 pp`; no sign when it rounds to zero. */
export function formatDifference(a: Figure, b: Figure, write: (value: number) => string): string {
  if (a == null || b == null) return "–";
  const text = write(Math.abs(a - b));
  if (!/[1-9]/.test(text)) return text;
  return `${a < b ? "−" : "+"}${text}`;
}
/** A share that is often below 1 %: `0.73%`. */
export const formatSmallShare = orDash((share) => `${TWO.format(share * 100)}%`);
/** How far `a` is from `b`, in percent of `b`: `−46.7%`. */
export const formatRelative = (a: Figure, b: Figure) => (a == null || !b ? "–" : formatDifference(a / b, 1, formatShare));
