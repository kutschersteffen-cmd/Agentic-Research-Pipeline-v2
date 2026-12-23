const NAMES = new Intl.DisplayNames(["en"], { type: "region" });

/** Every country's English name with its two-letter code. The browser also names codes that are none of today's countries: groups, test codes,
 * islands without a code of their own, and codes of the past (`DD`), which it leads to a country of today. */
const NOT_COUNTRIES = "AC CP CQ DG EA EU EZ IC QO TA UN XA XB ZZ".split(" ");
const LETTERS = [..."ABCDEFGHIJKLMNOPQRSTUVWXYZ"];
const CODES = new Map(
  LETTERS.flatMap((a) => LETTERS.map((b) => a + b))
    .filter((code) => NAMES.of(code) !== code && !NOT_COUNTRIES.includes(code) && Intl.getCanonicalLocales(`und-${code}`)[0] === `und-${code}`)
    .map((code) => [NAMES.of(code)!, code]),
);
export const COUNTRY_NAMES = [...CODES.keys()].sort();

/** The code of a country typed as its English name or as its code, null when there is none. */
export function countryCode(text: string): string | null {
  const wanted = text.trim().toLowerCase();
  for (const [name, code] of CODES) if (name.toLowerCase() === wanted || code.toLowerCase() === wanted) return code;
  return null;
}

/** `DE` as `Germany`; a country stored as a name stays as it is. */
export const countryName = (country: string | null | undefined): string | null => (country && /^[A-Z]{2}$/.test(country) ? NAMES.of(country) ?? country : country || null);
