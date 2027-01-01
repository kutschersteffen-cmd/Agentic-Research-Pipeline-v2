import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useMe } from "../../../../lib/reviewer";
import { toggledList } from "../../../../lib/toggledList";
import { portfoliosQuery } from "../../../data_hub/portfolios/queries";
import { Choice } from "../Choice";
import { DeskForm, Field } from "../DeskForm";
import { yearOf } from "../engagementList";
import { send, useReportChange } from "./api";
import { FOR_CLIENTS, KIND_NOTES, KINDS, reportPath, REPORTS, type Kind } from "./reports";
import { DayField } from "../../../../components/DayField";

function Portfolios({ chosen, onChange }: { chosen: string[]; onChange: (ids: string[]) => void }) {
  const portfolios = useQuery(portfoliosQuery).data;
  return (
    <fieldset className="dk-themes dk-portfolios">
      <legend>Portfolios</legend>
      {portfolios?.length === 0 && <p className="muted">No portfolio is loaded.</p>}
      <div className={(portfolios?.length ?? 0) > 10 ? "scroll-box" : undefined}>
        {portfolios?.map((p) => <div key={p.portfolio_id}><label><input type="checkbox" checked={chosen.includes(p.portfolio_id)} onChange={() => onChange(toggledList(chosen, p.portfolio_id))} />{p.name}</label></div>)}
      </div>
    </fieldset>
  );
}

/** Kind, year and, for a client, the portfolios; everything else comes from the record. */
export function NewReport() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const sees = useMe()?.roles?.includes("holdings_reader") ?? false;
  const asked = params.get("kind");
  const [kind, setKind] = useState<Kind | null>(asked && asked in KINDS ? (asked as Kind) : null);
  const [year, setYear] = useState(String(yearOf(params.get("year"))));
  const [due, setDue] = useState("");
  const [portfolios, setPortfolios] = useState<string[]>([]);
  const create = useReportChange();
  const { voice, client, ...others } = KINDS;
  const forClient = kind !== null && FOR_CLIENTS.includes(kind);
  const submit = () => create.mutate(() => send.create({ kind: kind!, year: Number(year), due: due || null, portfolio_ids: forClient ? portfolios : [] }), { onSuccess: (r) => void navigate(reportPath(r.id).slice(1)) });
  return (
    <DeskForm list={REPORTS} title="New report" save="Create" pending={create.isPending || (forClient && portfolios.length === 0)} sending={create.isPending} error={create.error} onSave={submit} onCancel={() => void navigate(`${REPORTS.slice(1)}?year=${year}`)}>
      <Choice label="Kind" options={sees ? { voice, client, ...others } : others} notes={KIND_NOTES} value={kind} onChange={setKind} />
      {forClient && <Portfolios chosen={portfolios} onChange={setPortfolios} />}
      <Field label="Year"><input type="number" className="dk-days" required min={2000} max={2100} value={year} onChange={(e) => setYear(e.target.value)} /></Field>
      <Field label="Due"><DayField value={due} onChange={setDue} /></Field>
      {!sees && <p className="muted">A client report needs access to holdings.</p>}
    </DeskForm>
  );
}
