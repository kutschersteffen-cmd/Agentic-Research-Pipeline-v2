// "Paste text" on the Overview: four figures read in the browser with fixed patterns. Nothing is stored.

export type Found = [label: string, value: string | null];

export function readPasted(text: string): Found[] {
  const grab = (re: RegExp): string | undefined => text.match(re)?.[1];
  const independent = grab(/([\d.]+)\s?%\s*(?:of [\w ]+ )?independent/i);
  const pay = grab(/pay[^$\d]{0,20}\$?\s?([\d.,]+)\s*million/i);
  const ratio = grab(/([\d,]+)\s*(?::1|to 1)/i);
  const nonAudit = grab(/non-audit(?: fees)?[^\d]{0,12}([\d.]+)\s?%/i);
  return [
    ["Board independence", independent ? `${independent}%` : null],
    ["CEO pay", pay ? `$${pay}m` : null],
    ["Pay ratio", ratio ? `${ratio}:1` : null],
    ["Non-audit fees", nonAudit ? `${nonAudit}%` : null],
  ];
}
