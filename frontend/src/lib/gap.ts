/** What holds two facts on one line apart (`Energy  United States`): an em space, never a dot. In headings, options and labels read aloud a comma does it. */
export const GAP = "\u2003";

/** A text the API joined with middle dots, as the screens show it. Exported files keep the dots. */
export const spaced = (text: string): string => text.replaceAll(" · ", GAP);
