import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../../../api/client";
import { detailOf } from "../../../lib/board";
import { useMe } from "../../../lib/reviewer";
import type { S } from "../../../types";
import { FindCompany } from "./AddCompany";
import { useEngagementList } from "./api";
import { Choice } from "./Choice";
import { ChooseAnother, DeskForm, Field } from "./DeskForm";
import { useStart } from "./engagementApi";
import { THEMES, themesText, yearOf, type ThemeId } from "./engagementList";
import { AlreadyOpen, engagementPath } from "./engagements";
import type { Expectation } from "./standards";
import { useGuidelines, useThemeNames } from "./standardsApi";
import { useFields } from "./useFields";
import { DayField } from "../../../components/DayField";

type Purpose = S["StartIn"]["purpose"];
const PURPOSES: Record<Purpose, string> = { change: "Ask for a change", information: "Ask for information" };
type Company = { id: string; name: string };
const asThemeId = (id: string | null) => (id && id in THEMES ? (id as ThemeId) : null);

type ObjectivesProps = { theme: ThemeId; sector: string | undefined; onPick: (expectation: Expectation) => void };

/** The objectives of what we expect on the theme; one tap fills the empty fields. */
function Objectives({ theme, sector, onPick }: ObjectivesProps) {
  const expectations = useGuidelines().data?.expectations ?? [];
  const offered = expectations.filter((e) => e.objective && e.theme_id === theme && (!sector || e.sectors.length === 0 || e.sectors.includes(sector)));
  if (offered.length === 0) return null;
  return (
    <div className="dk-row"><span>From our expectations</span>
      <div className="dk-offers">{offered.map((e) => <button key={e.id} type="button" className="link-button" onClick={() => onPick(e)}>{e.objective}</button>)}</div>
    </div>
  );
}

/** The fields once the company is known. Its themes on this year's list come first; another one is allowed. */
function StartForm({ company, theme: asked, onChooseAnother }: { company: Company; theme: ThemeId | null; onChooseAnother: () => void }) {
  const year = yearOf(null);
  const listed = useEngagementList(year).data?.companies.find((c) => c.company_uuid === company.id);
  const me = useMe();
  const navigate = useNavigate();
  const [purpose, setPurpose] = useState<Purpose>("change");
  const [picked, setTheme] = useState(asked);
  const names = useThemeNames();
  const { form, bind, fill } = useFields({ goal: "", measured_by: "", until: "", question: "" });
  const [typedLead, setLead] = useState<string | null>(null);
  const start = useStart();
  const theme = picked ?? (listed?.themes[0] as ThemeId | undefined) ?? "transition";
  const lead = typedLead ?? listed?.lead ?? me?.name ?? "";
  const what = purpose === "change" ? { goal: form.goal, measured_by: form.measured_by, until: form.until } : { question: form.question };
  const cancel = () => void navigate("/engagements");
  return (
    <DeskForm list={"#/engagements"} title="New engagement" save="Start" pending={start.isPending} error={start.error instanceof AlreadyOpen ? null : start.error} refused={start.error instanceof AlreadyOpen} onCancel={cancel}
      onSave={() => start.mutate({ company_uuid: company.id, purpose, theme_id: theme, lead, ...what }, { onSuccess: (id) => void navigate(engagementPath(id).slice(1)) })}>
      <div className="dk-row"><span>Company</span><p className="dk-picked"><b>{company.name}</b><ChooseAnother onChoose={onChooseAnother} /></p></div>
      <Choice label="Purpose" options={PURPOSES} notes={{ information: "Counted apart, without a goal and steps" }} value={purpose} onChange={setPurpose} />
      {purpose === "change" ? (
        <>
          <Field label="What should change"><textarea rows={2} required {...bind("goal")} /></Field>
          {!form.goal.trim() && <Objectives theme={theme} sector={listed?.sector} onPick={(e) => fill({ goal: e.objective!, measured_by: form.measured_by || (e.measured_by ?? "") })} />}
          <Field label="Measured by"><textarea rows={2} placeholder="Optional" {...bind("measured_by")} /></Field>
          <Field label="Until"><DayField required value={form.until} onChange={(until) => fill({ until })} /></Field>
        </>
      ) : <Field label="What we want to know"><textarea rows={2} required {...bind("question")} /></Field>}
      <Field label="Theme" note={listed ? (listed.themes.includes(theme) ? undefined : `Not on the engagement list ${year} for this company.`) : `The company is not on the engagement list ${year}.`}>
        <select value={theme} onChange={(e) => setTheme(e.target.value as ThemeId)}>{Object.entries(names).map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select>
      </Field>
      {listed && <div className="dk-row"><span>On the list for</span><p>{themesText(listed, names)}</p></div>}
      <Field label="Lead"><input required value={lead} onChange={(e) => setLead(e.target.value)} /></Field>
      {start.error instanceof AlreadyOpen && <p className="error-text" role="alert">{start.error.message} <a href={engagementPath(start.error.engagementId)}>Open it</a></p>}
    </DeskForm>
  );
}

/** `#/engagements/new[?company=<uuid>[&theme=<id>]]`. */
export function NewEngagement({ companyUuid, theme }: { companyUuid: string | null; theme: string | null }) {
  const [company, setCompany] = useState<Company | null>(null);
  const [givenId, setGivenId] = useState(companyUuid);
  const given = useQuery({ queryKey: ["company", givenId], queryFn: () => api.getCompany(givenId!), staleTime: Infinity, enabled: !!givenId });
  const known = company ?? (givenId && given.data ? { id: given.data.id, name: given.data.name } : null);
  if (givenId && given.isError) return <p className="error-text" role="alert">{detailOf(given.error)}</p>;
  if (givenId && !known) return <p className="muted loading" role="status">Loading…</p>;
  if (known) return <StartForm key={known.id} company={known} theme={company ? null : asThemeId(theme)} onChooseAnother={() => { setCompany(null); setGivenId(null); }} />;
  return (
    <div className="dk-add">
      <h2>New engagement</h2>
      <div className="dk-row"><span>Company</span><FindCompany onPick={setCompany} /></div>
      <div className="dk-actions"><a className="wg-button" href="#/engagements">Cancel</a></div>
    </div>
  );
}
