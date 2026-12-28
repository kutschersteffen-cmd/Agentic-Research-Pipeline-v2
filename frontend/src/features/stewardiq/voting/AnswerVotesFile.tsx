import "../../../styles/voting.css";
import { useEffect, useMemo } from "react";
import { comparingOf } from "./benchmark";
import { leadOf } from "./CompanyBar";
import type { FileFormat, Sheet } from "./files";
import { FileStage, type FilePart } from "./FileStage";
import { german, germanNames, germanText, inGerman } from "./german";
import { fileSubtitle } from "./layouts";
import { FIRST_LOOK } from "./look";
import { InFileContext } from "./openDetails";
import { Content } from "./PageWidget";
import { recordWidgets, useVoteRecords, type Records } from "./voteRecord";

export type FileRecord = { company: string; lead: string; sheets: (Pick<Sheet, "title" | "subtitle" | "columns" | "rows" | "png"> & { wide: boolean })[] };
type Props = { companies: string[]; language: "de" | "en"; format: FileFormat; onDrawn: (records: FileRecord[]) => void; onFailed: (message: string) => void };

/** The voting record of every company of an answer, drawn beside the page for its file. */
export function AnswerVotesFile(props: Props) {
  const { data, failed } = useVoteRecords(props.companies);
  const { onFailed } = props;
  useEffect(() => { if (failed) onFailed("The votes for the file could not be loaded. Try again."); }, [failed, onFailed]);
  return data && <Drawn data={data} {...props} />;
}

type Table = Pick<Sheet, "subtitle" | "columns" | "rows">;
/** What our guideline expects is stored in English only: that column stays out, the one before it names the guideline. */
function germanTable({ subtitle, columns, rows }: Table): Table {
  const kept = columns.flatMap((name, i) => (name === german("Our guideline expects") ? [] : [i]));
  const cell = (value: Sheet["rows"][number][number]) => (typeof value === "string" ? value.replaceAll("(derived)", "(abgeleitet)") : value);
  return { subtitle: germanText(subtitle), columns: kept.map((i) => columns[i]), rows: rows.map((row) => kept.map((i) => cell(row[i]))) };
}

const SOURCE = {
  en: "The data of the Proxy Desk when this file was made. It is not part of the audit trail of the answer.",
  de: "Daten des Proxy Desk zum Zeitpunkt dieser Datei. Sie gehören nicht zum Audit Trail der Antwort.",
};
const LINES_ONLY = { ...FIRST_LOOK, as: "lines" as const }; // the reasons stand in the table

function Drawn({ data: { votes, names, records }, language, format, onDrawn, onFailed }: Props & { data: Records }) {
  const inGermanWords = language === "de";
  const comparing = useMemo(() => comparingOf(null, null, votes), [votes]);
  const say = inGermanWords ? german : (text: string) => text;
  const widgets = useMemo(recordWidgets, []);
  const parts = records.flatMap(({ company, selected }) => {
    const shared = { votes, selected, filters: company.filters, names: inGermanWords ? germanNames(names) : names, values: true, company, comparing, look: LINES_ONLY, onLook: () => {}, onCompared: () => {} };
    return widgets.map((w): FilePart => ({
      key: `${company.key} ${w.id}`, wide: w.size > 3, broad: format === "pptx", title: w.title, about: [say(fileSubtitle(w, true))],
      chart: <Content {...shared} widget={{ ...w, table: false }} />, table: <Content {...shared} widget={{ ...w, table: true }} />,
    }));
  });
  const done = (sheets: Sheet[]) => onDrawn(records.map(({ company, selected }, i) => ({
    company: company.name, lead: `${say(leadOf(votes, selected, company, undefined))} ${SOURCE[language]}`,
    sheets: sheets.slice(i * widgets.length, (i + 1) * widgets.length).map(({ title, subtitle, columns, rows, png }, j) => ({ title, png, wide: widgets[j].size > 3, ...(inGermanWords ? germanTable({ subtitle, columns, rows }) : { subtitle, columns, rows }) })),
  })));
  return <InFileContext.Provider value={true}><FileStage parts={parts} palette="App" format={format} words={inGermanWords ? inGerman : undefined} onDrawn={done} onFailed={onFailed} /></InFileContext.Provider>;
}
