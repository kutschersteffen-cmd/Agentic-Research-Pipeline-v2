const NAMES = new Intl.DisplayNames(["en"], { type: "region" });

/** `DE` as `Germany`; a country stored as a name stays as it is. */
export const countryName = (country: string | null | undefined): string | null => (country && /^[A-Z]{2}$/.test(country) ? NAMES.of(country) ?? country : country || null);
