import { useId, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { typedApi, unwrap } from "../../../api/typedClient";
import { announce } from "../../../lib/announce";
import { needsOverrideReason } from "../../../lib/holdings";
import type { IntakeResult, S } from "../../../types";
import { IntakeFailure } from "./IntakeFailure";
import { NOT_SET, STYLES, legalEntityOf, styleOf, type Style } from "./labels";
import { allPortfolioReads, portfoliosQuery } from "./queries";

const EMPTY = {
  kind: "portfolio" as "portfolio" | "index", holderId: "", asOf: "", provider: "default", decimal: "." as "." | ",",
  weightUnit: "percent" as "percent" | "fraction", reason: "",
};
type FileFields = typeof EMPTY;
type Labels = Partial<S["PortfolioPatch"]>;

const uploadMessage = (r: IntakeResult): string =>
  [
    r.status === "unchanged" ? "No change" : `Revision ${r.revision} written (${r.rows} rows)`,
    ...(r.unresolved.length ? [`${r.unresolved.length} ISINs not in the security master (see Data Hub · Security Master)`] : []),
  ].join("; ");

/** Loads the file, then stores the labels that differ from the portfolio's own. The file stays loaded when the labels fail. */
async function uploadAndLabel({ file, fields, labels }: { file: File; fields: FileFields; labels: Labels }) {
  const holderId = fields.holderId.trim();
  const result = await api.uploadHoldings({
    file, holder_id: holderId, kind: fields.kind, as_of: fields.asOf, provider: fields.provider, decimal: fields.decimal,
    weight_unit: fields.weightUnit, override_reason: fields.reason.trim() || undefined,
  });
  const portfolioId = fields.kind === "portfolio" ? holderId : null;
  const done = { message: uploadMessage(result), portfolioId, labelsFailed: null as string | null };
  if (!portfolioId || Object.keys(labels).length === 0) return done;
  try {
    const body = labels as S["PortfolioPatch"]; // only what is sent changes; the generated type wants every field
    unwrap(await typedApi.PATCH("/api/portfolio/portfolios/{portfolio_id}", { params: { path: { portfolio_id: portfolioId } }, body }));
  } catch (error) {
    done.labelsFailed = `The holdings are loaded, but legal entity and style were not saved: ${(error as Error).message}`;
  }
  return done;
}

/** One holdings file of a portfolio or an index, with the portfolio's legal entity and style. */
export function HoldingsUpload() {
  const [fields, setFields] = useState(EMPTY);
  const [file, setFile] = useState<File | null>(null);
  const [typed, setTyped] = useState<{ legalEntity?: string; style?: Style | "" }>({}); // until typed, a known portfolio's own labels show
  const fileInput = useRef<HTMLInputElement>(null);
  const reasonInput = useRef<HTMLInputElement>(null);
  const [holders, entities] = [useId(), useId()];
  const queryClient = useQueryClient();
  const portfolios = useQuery(portfoliosQuery).data ?? [];
  const known = portfolios.find((p) => p.portfolio_id === fields.holderId.trim());
  const stored = { legalEntity: (known && legalEntityOf(known)) ?? "", style: (known && styleOf(known)) ?? "" };
  const { legalEntity, style } = { ...stored, ...typed };
  const upload = useMutation({
    mutationFn: uploadAndLabel,
    onSuccess: ({ message }) => {
      announce(message);
      setFile(null);
      if (fileInput.current) fileInput.current.value = "";
      setFields((f) => ({ ...f, reason: "" }));
      setTyped({});
      void queryClient.invalidateQueries(allPortfolioReads);
    },
    onError: (error: Error) => {
      if (needsOverrideReason(error)) reasonInput.current?.focus();
    },
  });

  const set = (change: Partial<FileFields>) => setFields((f) => ({ ...f, ...change }));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!file) return;
    const labels: Labels = {};
    if (legalEntity.trim() !== stored.legalEntity) labels.legal_entity = legalEntity.trim() || null;
    if (style !== stored.style) labels.style = (style || null) as Style | null;
    upload.mutate({ file, fields, labels });
  };
  return (
    <form onSubmit={submit}>
      <h2>Holdings file</h2>
      <div className="pf-fields">
        <label className="pf-field">File
          <input ref={fileInput} type="file" accept=".csv,.xlsx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} required />
        </label>
        <label className="pf-field">Kind
          <select value={fields.kind} onChange={(e) => set({ kind: e.target.value as FileFields["kind"] })}>
            <option value="portfolio">Portfolio</option>
            <option value="index">Index</option>
          </select>
        </label>
        <label className="pf-field">Holder id
          <input list={holders} value={fields.holderId} onChange={(e) => set({ holderId: e.target.value })} required />
        </label>
        <datalist id={holders}>{portfolios.map((p) => <option key={p.portfolio_id} value={p.portfolio_id}>{p.name}</option>)}</datalist>
        <label className="pf-field">As of<input type="date" value={fields.asOf} onChange={(e) => set({ asOf: e.target.value })} required /></label>
        <label className="pf-field">Legal entity
          <input list={entities} value={legalEntity} disabled={fields.kind === "index"} onChange={(e) => setTyped((t) => ({ ...t, legalEntity: e.target.value }))} />
        </label>
        <datalist id={entities}>{[...new Set(portfolios.flatMap((p) => legalEntityOf(p) ?? []))].map((name) => <option key={name} value={name} />)}</datalist>
        <label className="pf-field">Style
          <select value={style} disabled={fields.kind === "index"} onChange={(e) => setTyped((t) => ({ ...t, style: e.target.value as Style | "" }))}>
            <option value="">{NOT_SET}</option>
            {STYLES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
          </select>
        </label>
        <label className="pf-field">Provider<input value={fields.provider} onChange={(e) => set({ provider: e.target.value })} /></label>
        <label className="pf-field">Decimal separator
          <select value={fields.decimal} onChange={(e) => set({ decimal: e.target.value as FileFields["decimal"] })}>
            <option value=".">Point (1,234.56)</option>
            <option value=",">Comma (1.234,56)</option>
          </select>
        </label>
        <label className="pf-field">Weights are
          <select value={fields.weightUnit} onChange={(e) => set({ weightUnit: e.target.value as FileFields["weightUnit"] })}>
            <option value="percent">Percent (5 = 5%)</option>
            <option value="fraction">Fraction (0.05 = 5%)</option>
          </select>
        </label>
        <label className="pf-field">Override reason (optional)
          <input ref={reasonInput} value={fields.reason} onChange={(e) => set({ reason: e.target.value })} />
        </label>
      </div>
      <button type="submit" className="btn-primary" disabled={upload.isPending || !file || !fields.holderId.trim() || !fields.asOf}>
        {upload.isPending ? "Uploading…" : "Upload holdings"}
      </button>
      {upload.data && (
        <p role="status">
          {upload.data.message}{upload.data.portfolioId && <>. <a href={`#/portfolios/${encodeURIComponent(upload.data.portfolioId)}`}>Open in Portfolio Analytics</a></>}
        </p>
      )}
      {upload.data?.labelsFailed && <p className="error-text" role="alert">{upload.data.labelsFailed}</p>}
      {upload.error && <IntakeFailure error={upload.error} />}
    </form>
  );
}
