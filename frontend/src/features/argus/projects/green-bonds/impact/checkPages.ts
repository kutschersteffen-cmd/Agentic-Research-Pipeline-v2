import type { FigureToCheck } from "./impactApi";

/** One page of a report with the counted figures read from it: a person looks at it once for all of them. */
export interface PageToCheck {
  id: string;
  document: string;
  page: number;
  figures: FigureToCheck[];
  /** Tonnes of avoided CO₂ a year the page adds to the portfolio. */
  tonnes: number;
}

/** The pages in the order they matter: most tonnes first, then the pages with other measures only. */
export function pagesToCheck(figures: FigureToCheck[]): PageToCheck[] {
  const pages = new Map<string, PageToCheck>();
  for (const f of figures) {
    const id = `${f.document}:${f.page}`;
    const page = pages.get(id) ?? { id, document: f.document, page: f.page, figures: [], tonnes: 0 };
    page.figures.push(f);
    if (f.field === "ghg_avoided") page.tonnes += f.held_part;
    pages.set(id, page);
  }
  return [...pages.values()].sort((a, b) => b.tonnes - a.tonnes);
}

export const isOpen = (figure: FigureToCheck) => !figure.confirmed_by;
export const openOf = (page: PageToCheck) => page.figures.filter(isOpen);

/** The number a person typed, `null` when it is none: `1,250.5` and `1 250.5` are read as printed in an English report. */
export function typedNumber(text: string): number | null {
  const plain = text.replace(/[,\s\u2019']/g, "");
  return /^-?\d+(\.\d+)?$/.test(plain) ? Number(plain) : null;
}

const digits = (text: string) => text.replace(/\D/g, "").replace(/^0+|0+$/g, "");

/** The number of a quote that states the value, as printed: 6,387,000 MWh is "6,387" in a column of GWh. `null` when none does. */
export function printedNumber(value: number | null, quote: string): string | null {
  if (!value) return null;
  return quote.match(/\d[\d.,]*\d|\d/g)?.find((n) => digits(n) === digits(String(value))) ?? null;
}
