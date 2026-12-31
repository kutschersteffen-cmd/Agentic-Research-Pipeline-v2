// How the Portfolios workspace writes its figures. A missing figure is a dash, never a zero.
const digits = (n: number) => new Intl.NumberFormat("en-US", { minimumFractionDigits: n, maximumFractionDigits: n });
const [WHOLE, ONE, TWO] = [digits(0), digits(1), digits(2)];

type Figure = number | null | undefined;
const orDash = (write: (value: number) => string) => (value: Figure) => (value == null ? "–" : write(value));

/** One decimal place; a value that is not zero but would read 0.0 gets up to two significant digits (`0.03`), and below 0.0001 the
 * text says so (`<0.0001`, `>-0.0001`), so that a small amount never reads as zero. */
function written(x: number, wrap: (digits: string) => string): string {
  const tenth = ONE.format(x);
  if (x === 0 || /[1-9]/.test(tenth)) return wrap(tenth);
  if (Math.abs(x) < 0.0001) return x > 0 ? `<${wrap("0.0001")}` : `>${wrap("-0.0001")}`;
  return wrap(String(Number(x.toPrecision(2))));
}
const volumeText = (digits: string) => `EUR ${digits}m`;
const shareText = (digits: string) => `${digits}%`;

/** Always in millions, so that portfolios compare at a glance: `EUR 160.0m`. */
export const formatVolume = orDash((eur) => written(eur / 1_000_000, volumeText));
export const formatTonnes = orDash((tonnes) => `${WHOLE.format(tonnes)} t`);
export const formatScore = orDash((score) => TWO.format(score));
export const formatIntensity = orDash((tonnesPerEurM) => ONE.format(tonnesPerEurM));
export const formatCount = orDash((count) => WHOLE.format(count));
/** A share of 1 as `31.3%`. */
export const formatShare = orDash((share) => written(share * 100, shareText));
/** The distance of two shares, in percentage points. */
export const formatPoints = orDash((share) => `${ONE.format(share * 100)} pp`);
/** Differences keep one decimal place: `0.03` more than nothing is a difference of `0.0`. */
const OF_A_DIFFERENCE = new Map<(value: number) => string, (value: number) => string>([
  [formatVolume, (eur) => volumeText(ONE.format(eur / 1_000_000))],
  [formatShare, (share) => shareText(ONE.format(share * 100))],
]);
/** `a` minus `b` with its sign, for example `+22.5 pp`; no sign when it rounds to zero. */
export function formatDifference(a: Figure, b: Figure, write: (value: number) => string): string {
  if (a == null || b == null) return "–";
  const text = (OF_A_DIFFERENCE.get(write) ?? write)(Math.abs(a - b));
  if (!/[1-9]/.test(text)) return text;
  return `${a < b ? "−" : "+"}${text}`;
}
/** A share that is often below 1 %: `0.73%`. */
export const formatSmallShare = orDash((share) => `${TWO.format(share * 100)}%`);
/** How far `a` is from `b`, in percent of `b`: `−46.7%`. */
export const formatRelative = (a: Figure, b: Figure) => (a == null || !b ? "–" : formatDifference(a / b, 1, formatShare));
