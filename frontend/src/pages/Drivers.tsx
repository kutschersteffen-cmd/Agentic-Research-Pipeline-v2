import "../styles/drivers.css";
import { useState, type FormEvent } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import { Field } from "../components/DriverField";
import { RdLabHead } from "../components/RdLabHead";
import { KINDS, STAGES, driverHash, linksText, stageText } from "../lib/drivers";
import { errorDetail } from "../lib/themeLayers";
import { useMe } from "../lib/reviewer";
import { Icon } from "../components/Icon";
import { LoadError } from "../components/LoadError";

const EMPTY = "No drivers yet. Import a folder with arp drivers import.";

/** `#/drivers`: the drivers (spec theme-drivers, slice 3), filtered by kind and stage, and the form for a new one. */
export function Drivers() {
  const [kind, setKind] = useState("");
  const [stage, setStage] = useState("");
  const [creating, setCreating] = useState(false);
  const me = useMe();
  const list = useQuery({
    queryKey: ["drivers", kind, stage],
    queryFn: async () => unwrap(await typedApi.GET("/api/drivers", { params: { query: { kind: kind || undefined, stage: stage || undefined } } })),
    placeholderData: keepPreviousData, // the table stays while a new filter loads
  });
  const filtered = kind !== "" || stage !== "";
  const canWrite = me?.role !== "viewer";

  return (
    <div className="page scr-page drv-page">
      <RdLabHead title="Drivers" purpose="Laws, policies and technology steps that move themes, and the activities and companies they reach."
        actions={canWrite && !creating ? <button type="button" onClick={() => setCreating(true)}><Icon name="Add" />New driver</button> : undefined} />
      {creating ? <NewDriver onCancel={() => setCreating(false)} /> : (
        <>
          <div className="drv-bar">
            <Field label="Kind">
              <select value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="">All</option>
                {KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
              </select>
            </Field>
            <Field label="Stage">
              <select value={stage} onChange={(e) => setStage(e.target.value)}>
                <option value="">All</option>
                {STAGES.map((s) => <option key={s} value={s}>{stageText(s)}</option>)}
              </select>
            </Field>
          </div>
          {list.isError && <LoadError what="The drivers" error={list.error} />}
          {list.isPending && <p className="muted loading" role="status">Loading the drivers…</p>}
          {list.data?.length === 0 && <p className="help-text">{filtered ? "No drivers match these filters." : EMPTY}</p>}
          {list.data && list.data.length > 0 && (
            <div className="table-wrap">
              <table className="data-table stack-on-phone">
                <thead><tr><th>Title</th><th>Kind</th><th>Jurisdiction</th><th>Stage</th><th>Links</th><th>Trend</th></tr></thead>
                <tbody>
                  {list.data.map((d) => (
                    <tr key={d.driver_id}>
                      <td data-label="Title"><a href={driverHash(d.driver_id)}>{d.title}</a></td>
                      <td data-label="Kind">{d.kind}</td>
                      <td data-label="Jurisdiction">{d.jurisdiction}</td>
                      <td data-label="Stage">{stageText(d.stage)}</td>
                      <td data-label="Links">{linksText(d.links_approved, d.links_proposed)}</td>
                      <td data-label="Trend">{d.trend?.flag ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}

/** The `POST /api/drivers` fields; on success the page goes to the new driver. */
function NewDriver({ onCancel }: { onCancel: () => void }) {
  const client = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: async (f: FormData) => {
      const text = (name: string) => String(f.get(name) ?? "").trim();
      const key = text("key");
      await unwrap(await typedApi.POST("/api/drivers", { body: {
        key, kind: text("kind"), title: text("title"), summary: text("summary"), jurisdiction: text("jurisdiction"), stage: text("stage"),
        stage_date: text("stage_date") || null, source: { url: text("url"), quote: text("quote"), location: text("location") },
        keywords: text("keywords").split(",").map((w) => w.trim()).filter(Boolean),
      } }));
      return key;
    },
    onSuccess: async (key) => {
      await client.invalidateQueries({ queryKey: ["drivers"] });
      window.location.hash = driverHash(`drv_${key}`);
    },
    onError: (e) => setError(errorDetail(e)),
  });
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError(null);
    create.mutate(new FormData(e.currentTarget));
  };
  return (
    <form className="drv-form" onSubmit={submit}>
      <Field label="Key"><input name="key" required pattern="[a-z0-9_]{1,60}" title="Lower-case letters, digits and underscores" /></Field>
      <Field label="Kind"><select name="kind" defaultValue={KINDS[0]}>{KINDS.map((k) => <option key={k} value={k}>{k}</option>)}</select></Field>
      <Field wide label="Title"><input name="title" required maxLength={200} /></Field>
      <Field wide label="Summary"><textarea name="summary" rows={2} /></Field>
      <Field label="Jurisdiction"><input name="jurisdiction" required placeholder="EU, DE, US or global" /></Field>
      <Field label="Stage"><select name="stage" defaultValue="proposed">{STAGES.map((s) => <option key={s} value={s}>{stageText(s)}</option>)}</select></Field>
      <Field label="As of"><input name="stage_date" type="date" /></Field>
      <Field wide label="Source URL"><input name="url" type="url" required placeholder="https://" /></Field>
      <Field wide label="Quote"><textarea name="quote" required rows={2} /></Field>
      <Field label="Location"><input name="location" required placeholder="Art. 2" /></Field>
      <Field label="Search words"><input name="keywords" placeholder="comma separated" /></Field>
      {error && <p className="error-text drv-wide" role="alert">{error}</p>}
      <p className="drv-actions drv-wide">
        <button type="submit" disabled={create.isPending} aria-busy={create.isPending}><Icon name="Save" />Save driver</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </p>
    </form>
  );
}
