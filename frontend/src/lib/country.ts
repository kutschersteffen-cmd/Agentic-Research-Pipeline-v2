const NAMES = new Intl.DisplayNames(["en"], { type: "region" });

/** The ISO 3166 codes of the countries of today, and Kosovo (`XK`). */
const CODES = (
  "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR " +
  "CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU " +
  "ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ " +
  "MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI " +
  "SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS XK YE YT ZA ZM ZW"
).split(" ");
export const COUNTRY_NAMES = CODES.map((code) => NAMES.of(code)!).sort();

/** Common names that the browser does not use for these countries. */
const ALSO: Record<string, string> = { turkey: "TR", usa: "US", "united states of america": "US", uk: "GB", "great britain": "GB", "czech republic": "CZ" };

/** The code of a country typed as its English name or as its code, null when there is none. */
export function countryCode(text: string): string | null {
  const wanted = text.trim().toLowerCase();
  return ALSO[wanted] ?? CODES.find((code) => code.toLowerCase() === wanted || NAMES.of(code)!.toLowerCase() === wanted) ?? null;
}

/** `DE` as `Germany`; a country stored as a name stays as it is. */
export const countryName = (country: string | null | undefined): string | null => (country && /^[A-Z]{2}$/.test(country) ? NAMES.of(country) ?? country : country || null);
