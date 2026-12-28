import type { Dimension } from "./cube";
import type { NameOf } from "./names";

/** The words of the voting record in German, for the file of an answer to a German question. The app itself is English. What a proposal or a
 * published reason says stays as it was published. */

const WORDS: Record<string, string> = {
  "Votes against, linked across meetings": "Gegenstimmen über die Hauptversammlungen",
  "Against management by year": "Gegen das Management nach Jahr",
  "What we voted against": "Wogegen wir gestimmt haben",
  "How we voted by year": "Unsere Stimmen nach Jahr",
  "Comparison with peers": "Vergleich mit ähnlichen Unternehmen",
  "This company, its sector in the region, and all our votes": "Dieses Unternehmen, sein Sektor in der Region und alle unsere Stimmen",
  "Items per category, against and not against": "Punkte je Thema, dagegen und nicht dagegen",
  "Votes for, against management and other votes": "Stimmen dafür, gegen das Management und andere",
  "Share against management in the same sector and region": "Anteil gegen das Management im selben Sektor und in derselben Region",
  "Every item we voted against, with its reason": "Jeder Punkt, gegen den wir gestimmt haben, mit Begründung",
  "Our votes against management at each meeting, the newest on the right. All years": "Unsere Stimmen gegen das Management je Hauptversammlung, die neueste rechts. Alle Jahre",
  "This company": "Dieses Unternehmen", "All our votes": "Alle unsere Stimmen", "Its sector": "Sein Sektor",
  "Against management": "Gegen das Management", "Not against": "Nicht dagegen", "Other votes": "Andere Stimmen",
  For: "Dafür", Against: "Dagegen", Abstain: "Enthaltung", Withhold: "Stimme verweigert", "Withhold, against management": "Stimme verweigert, gegen das Management",
  "Abstain, against management": "Enthaltung, gegen das Management", "For, against management": "Dafür, gegen das Management",
  Year: "Jahr", Items: "Punkte", "Share against": "Anteil dagegen", "Sector in the region": "Sektor in der Region", Category: "Thema", Company: "Unternehmen",
  Date: "Datum", "Item no.": "Nr.", Item: "Punkt", "Our vote": "Unsere Stimme", "Published reason": "Veröffentlichte Begründung", Guideline: "Richtlinie",
  "Our guideline expects": "Unsere Richtlinie erwartet",
  "No vote against management.": "Keine Stimme gegen das Management.", "No votes in this selection.": "Keine Stimmen in dieser Auswahl.",
  "No item was voted against at two meetings, so there is no line.": "Gegen keinen Punkt wurde auf zwei Hauptversammlungen gestimmt, daher gibt es keine Linie.",
  "A reason marked (derived) follows from the type of item, all others are published": "Eine Richtlinie mit (abgeleitet) folgt aus der Art des Punktes, alle anderen nennt die veröffentlichte Begründung",
  "The filing names no reason for these votes.": "Die Meldung nennt für diese Stimmen keinen Grund.",
};
const CATEGORIES: Record<string, string> = {
  "DIRECTOR ELECTIONS": "Wahl der Direktoren", "CORPORATE GOVERNANCE": "Unternehmensführung", "SECTION 14A SAY-ON-PAY VOTES": "Vergütung (Say on Pay)", "CAPITAL STRUCTURE": "Kapitalstruktur",
  "EXTRAORDINARY TRANSACTIONS": "Außerordentliche Transaktionen", "AUDIT-RELATED": "Abschlussprüfung", "SHAREHOLDER RIGHTS AND DEFENSES": "Aktionärsrechte", "ENVIRONMENT OR CLIMATE": "Umwelt und Klima",
  "OTHER SOCIAL ISSUES": "Andere soziale Themen", COMPENSATION: "Vergütung", "HUMAN RIGHTS OR HUMAN CAPITAL/WORKFORCE": "Menschenrechte und Belegschaft",
  "DIVERSITY, EQUITY, AND INCLUSION": "Vielfalt und Inklusion", "INVESTMENT COMPANY MATTERS": "Fondsangelegenheiten",
};
const GUIDELINES: Record<string, string> = {
  "Auditor tenure and rotation": "Amtszeit und Wechsel des Prüfers", "Discharge of board and management": "Entlastung", "Financial statements and audit opinion": "Abschluss und Prüfungsurteil",
  "Non-audit fees": "Honorare außerhalb der Prüfung", "Board composition": "Zusammensetzung des Boards", "Board meeting attendance": "Teilnahme an Sitzungen", "Separation of chair and CEO": "Trennung von Chair und CEO",
  "Key committee independence": "Unabhängigkeit der Ausschüsse", "Election practices": "Wahlverfahren", "Board gender diversity": "Frauenanteil im Board", "Board independence": "Unabhängigkeit des Boards",
  "Director overboarding": "Zu viele Mandate", "Responsiveness to shareholder dissent": "Reaktion auf Widerspruch der Aktionäre", "Dividend and capital allocation": "Dividende und Kapitalverwendung",
  "Mergers and acquisitions": "Fusionen und Übernahmen", "One share, one vote": "Eine Aktie, eine Stimme", "Related-party transactions": "Geschäfte mit nahestehenden Parteien", "Share buybacks": "Aktienrückkäufe",
  "Share issuance": "Ausgabe neuer Aktien", "Takeover defences": "Abwehr von Übernahmen", "Climate disclosure": "Klimaberichterstattung", "Say-on-climate votes": "Abstimmungen über Klimapläne",
  "Climate shareholder proposals": "Aktionärsanträge zum Klima", "Climate targets": "Klimaziele", "Default for routine and unlisted items": "Regel für übrige Punkte", "Governance controversies": "Governance-Verstöße",
  "Governance shareholder proposals": "Aktionärsanträge zur Governance", "Executive pay": "Vergütung des Managements", "Remuneration disclosure": "Transparenz der Vergütung", "Equity incentive plans": "Aktienprogramme",
  "Sustainability metrics in pay": "Nachhaltigkeit in der Vergütung", "Non-executive fees": "Vergütung der Aufsichtsmitglieder", "Pay-for-performance alignment": "Vergütung nach Leistung", "Pay quantum": "Höhe der Vergütung",
  "Say-on-pay: overall stance": "Vergütungsabstimmung insgesamt", "Severance and change of control": "Abfindungen und Kontrollwechsel", "Shareholder rights": "Aktionärsrechte", "Social shareholder proposals": "Aktionärsanträge zu Sozialem",
  "Voting as an engagement escalation": "Abstimmung als Eskalation des Dialogs",
};
const REGIONS: Record<string, string> = { "North America": "Nordamerika", Europe: "Europa", "Asia Pacific": "Asien-Pazifik", "Latin America": "Lateinamerika", Japan: "Japan" };
const MONTHS: Record<string, string> = { Jan: "Januar", Feb: "Februar", Mar: "März", Apr: "April", May: "Mai", Jun: "Juni", Jul: "Juli", Aug: "August", Sep: "September", Oct: "Oktober", Nov: "November", Dec: "Dezember" };
const region = (text: string) => Object.entries(REGIONS).reduce((t, [en, de]) => t.replace(en, de), text);
const share = (text: string) => text.replace(/(\d)\.(\d)/g, "$1,$2").replace(/(\d)%/g, "$1 %");

/** Texts with something in them. */
const PATTERNS: [RegExp, (...found: string[]) => string][] = [
  [/^(\d+) of (\d+) against$/, (_, n, all) => `${n} von ${all} dagegen`],
  [/^(\d+) of (\d+)$/, (_, n, all) => `${n} von ${all}`],
  [/^([\d,]+) items?$/, (_, n) => `${n.replaceAll(",", ".")} ${n === "1" ? "Punkt" : "Punkte"}`],
  [/^(\d{1,2}) ([A-Z][a-z]{2}) (\d{4})$/, (all, day, month, year) => (MONTHS[month] ? `${day}. ${MONTHS[month]} ${year}` : all)],
  [/^[\d,.]+%$/, (all) => share(all)],
  [/^((?:\S+ +)?)Election: (.*)$/, (_, number, who) => `${number}Wahl: ${who}`],
  [/^The eight with the most items of the (\d+) companies in (.*) with at least 30 items\. All years\.$/, (_, n, place) => `Von ${n} Unternehmen in ${region(place)} mit mindestens 30 Punkten höchstens acht, die mit den meisten Punkten. Alle Jahre.`],
  [/^(We|The index fund) voted against management on (\d+) of (\d+) items \((.*?%)\)\. (?:Our|Its) average across all companies is (.*?%)(?:, and (.*?%) for (.*) in (.*))?\.$/,
    (_, who, n, all, own, average, sector, name, place) => `${who === "We" ? "Wir haben" : "Der Indexfonds hat"} bei ${n} von ${all} Punkten gegen das Management gestimmt (${share(own)}). Der Durchschnitt über alle Unternehmen ist ${share(average)}${sector ? `, im Sektor ${name} in ${region(place)} ${share(sector)}` : ""}.`],
];

export function german(text: string): string {
  const said = text.trim();
  if (WORDS[said]) return text.replace(said, WORDS[said]);
  for (const [pattern, write] of PATTERNS) if (pattern.test(said)) return text.replace(said, () => said.replace(pattern, write));
  return region(text);
}

export const germanNames = (names: NameOf): NameOf => (dimension: Dimension, key: string) => (dimension === "category" && CATEGORIES[key]) || (dimension === "guideline" && GUIDELINES[names(dimension, key)]) || german(names(dimension, key));

/** Several sentences, each on its own. */
export const germanText = (text: string) => german(text).split(/(?<=\.) (?=[A-Z])/).map((s) => german(s.replace(/\.$/, "")) + (s.endsWith(".") ? "." : "")).join(" ");

/** Writes every text inside the element in German. */
export function inGerman(element: Element) {
  const texts = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const node = texts.currentNode;
    const said = german(node.textContent ?? "");
    if (said !== node.textContent) node.textContent = said;
  }
}
