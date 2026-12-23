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
