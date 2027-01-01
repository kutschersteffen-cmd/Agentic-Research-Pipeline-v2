import { RowsLoading } from "../components/ui/RowsLoading";
import "../styles/drivers.css";
import { useState, type FormEvent } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import { Field } from "../components/DriverField";
import { RdLabHead } from "../components/RdLabHead";
import { KINDS, STAGES, driverHash, kindText, linksText, placeText, stageLabel } from "../lib/drivers";
import { errorDetail } from "../lib/themeLayers";
import { useMe } from "../lib/reviewer";
import { DayField } from "../components/DayField";
import { Icon } from "../components/Icon";
import { EmptyCard } from "../components/EmptyCard";
import { useListSearch } from "../lib/useListSearch";
import { LoadError } from "../components/LoadError";
import { storing } from "../lib/storing";
import { GAP } from "../lib/gap";

const EMPTY = "Add one, or import a folder with arp drivers import.";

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

  const { shown, search } = useListSearch(list.data ?? [], (d) => `${d.title} ${placeText(d.jurisdiction)}`, "Search driver", true);
  return (
    <div className="page scr-page drv-page">
      <RdLabHead title="Drivers" above={[{ label: "Theme Radar", href: "#/emergingThemes" }]} purpose="Laws, policies and technology that move themes, with the companies they reach."
        actions={canWrite && !creating ? <button type="button" onClick={() => setCreating(true)}><Icon name="Add" />New driver</button> : undefined} />
      {creating ? <NewDriver onCancel={() => setCreating(false)} /> : (
        <>
          <div className="drv-bar">
            {search}
            <div className="chips" role="group" aria-label="Kind">
              <button type="button" aria-pressed={kind === ""} onClick={() => setKind("")}>All</button>
              {KINDS.map((k) => <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(kind === k ? "" : k)}>{kindText(k)}</button>)}
            </div>
            <div className="chips" role="group" aria-label="Stage">
              <button type="button" aria-pressed={stage === ""} onClick={() => setStage("")}>Any stage</button>
              {STAGES.map((s) => <button key={s} type="button" aria-pressed={stage === s} onClick={() => setStage(stage === s ? "" : s)}>{stageLabel(s)}</button>)}
            </div>
          </div>
          {list.isError && <LoadError what="The drivers" error={list.error} />}
          {list.isPending && <RowsLoading rows={8} what="Loading the drivers…" compact />}
          {list.data?.length === 0 && (filtered
            ? <EmptyCard title="No driver of this kind" text="Take another kind or stage, or add one with New driver." />
            : <EmptyCard title="No drivers yet" text={EMPTY} />)}
          {list.data && list.data.length > 0 && (
            <div className="table-wrap">
              <table className="data-table phone-rows">
                <thead><tr><th>Driver</th><th>Kind</th><th>Where</th><th>Stage</th><th>Links</th></tr></thead>
                <tbody>
                  {shown.map((d) => (
                    <tr key={d.driver_id}>
                      <td data-name><a href={driverHash(d.driver_id)}>{d.title}</a></td>
                      <td data-label="Kind">{kindText(d.kind)}</td>
                      <td data-label="Where">{placeText(d.jurisdiction)}</td>
                      <td data-label="Stage">{stageLabel(d.stage)}</td>
                      <td data-label="Links">
                        {linksText(d.links_approved, d.links_proposed)}
                        {d.links_proposed > 0 && <span className="drv-wait"> <Icon name="Waiting for you" />to approve</span>}
                        {d.trend && <span className="muted">{GAP}Trend: {d.trend.flag}</span>}
                      </td>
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
      await storing(async () => unwrap(await typedApi.POST("/api/drivers", { body: {
        key, kind: text("kind"), title: text("title"), summary: text("summary"), jurisdiction: text("jurisdiction"), stage: text("stage"),
        stage_date: text("stage_date") || null, source: { url: text("url"), quote: text("quote"), location: text("location") },
        keywords: text("keywords").split(",").map((w) => w.trim()).filter(Boolean),
      } })));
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
      <Field label="Kind"><select name="kind" defaultValue={KINDS[0]}>{KINDS.map((k) => <option key={k} value={k}>{kindText(k)}</option>)}</select></Field>
      <Field wide label="Title"><input name="title" required maxLength={200} /></Field>
      <Field wide label="Summary"><textarea name="summary" rows={2} /></Field>
      <Field label="Jurisdiction"><input name="jurisdiction" required placeholder="EU, DE, US or global" /></Field>
      <Field label="Stage"><select name="stage" defaultValue="proposed">{STAGES.map((s) => <option key={s} value={s}>{stageLabel(s)}</option>)}</select></Field>
      <Field label="As of"><DayField name="stage_date" /></Field>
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
