import { useId, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useLocation, useSearchParams } from "react-router-dom";
import { api, fetchFile } from "../../../api/client";
import { FileLink } from "../../../components/FileLink";
import { Icon } from "../../../components/Icon";
import { previousMonth } from "../../../lib/holdings";
import { holdersQuery, portfoliosQuery } from "../portfolios/queries";
import { useHubAccess } from "../release/access";
import { refusalOf, useStep } from "../release/api";
import { dayText } from "../release/format";
import { Section } from "../release/parts";
import { checkFile, loadFile, type FileFeed, type Load, type LoadOptions, type Overview, type Upload } from "./api";
import { CheckResult, Columns } from "./CheckResult";
import { FIELDS, stillNeeded } from "./columns";
import { counted, FEEDS, FILE_FEEDS, loadHref } from "./hubText";
import { NextStep, NoRole, WithOverview } from "./parts";

/** `#/feeds/load/<feed>?source=&date=`: choose a file, answer what ARP cannot read from it, see what it changes, load it. */
export function Wizard({ feed }: { feed: FileFeed }) {
  const { search } = useLocation(); // after a load the next step leads here again with another portfolio: a new start
  return <WithOverview title={`Load ${FILE_FEEDS[feed]}`} above={[FEEDS]}>{(overview) => <Steps key={search} feed={feed} overview={overview} />}</WithOverview>;
}

const ELSEWHERE = " other";
type Fields = { source: string; other: string; date: string };

function Steps({ feed, overview }: { feed: FileFeed; overview: Overview }) {
  const formId = useId();
  const { mayPrepare } = useHubAccess();
  const [query] = useSearchParams();
  const [fields, setFields] = useState<Fields>(() => ({ source: query.get("source") ?? "", other: "", date: firstDate(feed, query.get("date"), overview) }));
  const [file, setFile] = useState<File | null>(null);
  const [columns, setColumns] = useState<Upload["columns"]>(null); // what a person said the headers hold
  const [remember, setRemember] = useState(false);
  const [picks, setPicks] = useState(0); // a new file field after a load, so that the same file can be chosen again
  const check = useMutation({ mutationFn: checkFile });
  const load = useStep(({ upload, options }: { upload: Upload; options: LoadOptions }) => loadFile(upload, options));
  const loaded = load.data as Load[] | undefined;
  const source = fields.source === ELSEWHERE ? fields.other.trim() : fields.source;
  const start = (of: File | null, said: Upload["columns"]) => { load.reset(); setColumns(said); if (of) check.mutate({ file: of, feed, source, asOf: fields.date, columns: said }); };
  const change = (next: Partial<Fields>) => { setFields((now) => ({ ...now, ...next })); check.reset(); load.reset(); };
  const again = () => { setFile(null); setColumns(null); setRemember(false); setPicks((n) => n + 1); check.reset(); load.reset(); };

  const asks = check.data?.needs_columns ? check.data : null;
  const chosen = columns ?? (asks && Object.fromEntries(asks.columns.map((c) => [c.header, c.field])));
  const checkButton = <button type="submit" form={formId} className={asks ? "btn-primary" : "secondary"} disabled={!file || check.isPending || load.isPending || (!!asks && stillNeeded(feed, chosen!).length > 0)} aria-busy={check.isPending}>Check file</button>;

  if (!mayPrepare) return <NoRole />;
  if (loaded) return <Loaded loads={loaded} overview={overview} onAgain={again} />;
  return (
    <>
      <StepsBar at={asks || check.data || check.isPending ? 1 : 0} />
      <form id={formId} className="dh-file" onSubmit={(e) => { e.preventDefault(); start(file, chosen); }}>
        <div className="pf-filters">
          {feed === "holdings" && <PortfolioSource fields={fields} onChange={change} />}
          {feed === "index" && <IndexSource fields={fields} onChange={change} />}
          {feed === "esg" && <label className="pf-field">Month<input type="month" required value={fields.date.slice(0, 7)} onChange={(e) => change({ date: e.target.value })} /></label>}
          {(feed === "holdings" || feed === "index") && <label className="pf-field">{feed === "index" ? "Constituents of" : "Holdings of"}<input type="date" aria-label="Date" required value={fields.date} onChange={(e) => change({ date: e.target.value })} /></label>}
          {!asks && checkButton}
        </div>
        <DropArea feed={feed} key={picks} file={file} onFile={(picked) => { setFile(picked); setRemember(false); check.reset(); start(picked, null); }} />
      </form>
      {feed === "security_master" && <p className="muted">This file replaces the whole Security Master. A single company is corrected under <a href="#/securityMaster?tab=companies">All companies</a>.</p>}
      {check.isPending && <p className="muted loading" role="status">Checking the file. Nothing is stored yet.</p>}
      {check.isError && <p className="error-text" role="alert">{refusalOf(check.error)}</p>}
      {asks && (
        <Columns feed={feed} columns={asks.columns} chosen={chosen!} onChoose={setColumns}>
          <label className="dh-check"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />Remember the columns for the next file with the same headers</label>
          {checkButton}
        </Columns>
      )}
      {check.data && !asks && (
        <CheckResult
          key={check.submittedAt} feed={feed} check={check.data} failure={load.error} loading={load.isPending}
          onLoad={(options) => load.mutate({ upload: check.variables!, options: { ...options, remember: !!columns && remember } })}
        />
      )}
    </>
  );
}

/** The date asked for in the address, else the one of the new state, else the one the feed should reach. Positions of a day to come do not exist. */
function firstDate(feed: FileFeed, asked: string | null, overview: Overview): string {
  const today = new Date().toISOString().slice(0, 10);
  const days = [asked, overview.new?.as_of, overview.feeds.find((f) => f.feed === feed)?.needed_as_of].filter((d) => !!d);
  const day = days.find((d) => feed === "esg" || d! <= today);
  if (feed === "esg") return day?.slice(0, 7) ?? previousMonth(new Date());
  return feed === "security_master" ? "" : day ?? "";
}

type Known = { id: string; name: string };
const knownPortfolios = (rows: Awaited<ReturnType<typeof portfoliosQuery.queryFn>>): Known[] => rows.map((p) => ({ id: p.portfolio_id, name: p.name || p.portfolio_id }));
const knownIndices = (rows: Awaited<ReturnType<typeof holdersQuery.queryFn>>): Known[] => rows.filter((h) => h.kind === "index").map((h) => ({ id: h.holder_id, name: h.name || h.holder_id }));

type SourceProps = { fields: Fields; onChange: (next: Partial<Fields>) => void };
const PortfolioSource = (props: SourceProps) => <Source what="Portfolio" known={useQuery({ ...portfoliosQuery, select: knownPortfolios }).data ?? []} {...props} />;
const IndexSource = (props: SourceProps) => <Source what="Index" known={useQuery({ ...holdersQuery, select: knownIndices }).data ?? []} {...props} />;

/** One portfolio or index, a new one, or whatever the file's own column says. */
function Source({ what, known, fields, onChange }: SourceProps & { what: "Portfolio" | "Index"; known: Known[] }) {
  const asked = fields.source && fields.source !== ELSEWHERE && !known.some((k) => k.id === fields.source) ? [{ id: fields.source, name: fields.source }] : [];
  return (
    <>
      <label className="pf-field pf-wide">{what}
        <select value={fields.source} onChange={(e) => onChange({ source: e.target.value })}>
          <option value="">As the file says</option>
          {[...asked, ...known].map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
          <option value={ELSEWHERE}>{what === "Index" ? "Another index" : "Another portfolio"}</option>
        </select>
      </label>
      {fields.source === ELSEWHERE && <label className="pf-field">Name<input required value={fields.other} onChange={(e) => onChange({ other: e.target.value })} /></label>}
    </>
  );
}

const STEPS = ["File", "Check", "Release"];

/** Where the person is: the file is chosen, then checked, then released with the new state. */
function StepsBar({ at }: { at: number }) {
  return (
    <ol className="dh-steps" aria-label="Steps">
      {STEPS.map((name, i) => <li key={name} aria-current={i === at ? "step" : undefined} data-done={i <= at}>{name}</li>)}
    </ol>
  );
}

/** Where the file is dropped or chosen; the template, or an example made from it, stands next to it. */
function DropArea({ feed, file, onFile }: { feed: FileFeed; file: File | null; onFile: (file: File | null) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const needed = FIELDS[feed].filter(([, , need]) => need).map(([, name]) => name).join(", ");
  const useExample = async () => onFile(await exampleFile(feed));
  return (
    <div
      className="dh-drop" data-over={over || undefined}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); onFile(e.dataTransfer.files[0] ?? null); }}
    >
      <Icon name="Upload" />
      <strong>{file ? file.name : "Drop the file here"}</strong>
      <p>CSV or Excel with {needed}. If a column has another name, ARP asks.</p>
      <input ref={input} type="file" aria-label="File" accept=".csv,.xlsx" className="visually-hidden" tabIndex={-1} onChange={(e) => onFile(e.target.files?.[0] ?? null)} />
      <span className="dh-drop-actions">
        <button type="button" className="btn-primary" onClick={() => input.current?.click()}><Icon name="Upload" />{file ? "Choose another file" : "Choose a file"}</button>
        <button type="button" className="secondary" onClick={() => void useExample()}>Use example file</button>
        <Template feed={feed} />
      </span>
    </div>
  );
}

const templateUrl = (feed: FileFeed) => feed === "security_master" ? api.securityMasterTemplateUrl() : feed === "esg" ? api.esgTemplateUrl("xlsx") : api.holdingsTemplateUrl(feed === "index" ? "index" : "portfolio", "xlsx");
const templateName = (feed: FileFeed, what: string) => `${feed}-${what}.${feed === "security_master" ? "csv" : "xlsx"}`;

/** The template of the feed, as a file the person could have chosen. */
async function exampleFile(feed: FileFeed): Promise<File> {
  const { blob } = await fetchFile(templateUrl(feed));
  return new File([blob], templateName(feed, "example"));
}

const Template = ({ feed }: { feed: FileFeed }) => <FileLink className="button-link secondary" url={templateUrl(feed)} name={templateName(feed, "template")}><Icon name="Download" />Download template</FileLink>;

function Loaded({ loads, overview, onAgain }: { loads: Load[]; overview: Overview; onAgain: () => void }) {
  const id = useId();
  const one = loads.length === 1 ? loads[0] : null;
  const rows = loads.reduce((n, l) => n + l.rows, 0);
  const day = loads.find((l) => l.as_of)?.as_of;
  return (
    <>
      <StepsBar at={2} />
      <div className="dr-status" role="status" aria-labelledby={id}>
        <div><h2 id={id}>{one ? `${one.name} is loaded` : `${loads.length} loads are in the new state`}</h2><p>{counted(rows, "row")}{day && ` for ${dayText(day)}`}. Everyone sees the data in use until the new state is released.</p></div>
        <span className="wg-actions">
          <button type="button" className="secondary" onClick={onAgain}>Load another file</button>
          {one && <a className="button-link secondary" href={loadHref(one)}>Open the load</a>}
        </span>
      </div>
      <Section title="Next step"><NextStep overview={overview} mayPrepare /></Section>
      <p><a href="#/dataHub">Back to Overview</a></p>
    </>
  );
}
