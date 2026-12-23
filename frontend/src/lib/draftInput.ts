/** Parsers for inputs that keep what is typed while they have focus (see DraftInput). */

export const parseList = (text: string): string[] =>
  text.split(",").map((p) => p.trim()).filter(Boolean);

export const listText = (items: string[]): string => items.join(", ");

