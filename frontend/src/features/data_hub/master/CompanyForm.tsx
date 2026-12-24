import { useState } from "react";
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { COUNTRY_NAMES } from "../../../lib/country";
import { SCHEMES, companiesQuery, createCompany, readAgain, schemeName, type Scheme } from "./queries";
import type { Done } from "./SecurityMasterPage";
import { Failure } from "./Shared";
import { Icon } from "../../../components/Icon";

/** A new company: a name and at least one identifier. With `securityId` that security is matched to it. */
export function CompanyForm({ securityId, submit, isin = "", onDone, onCancel }: { securityId?: string; submit: string; isin?: string; onDone: Done; onCancel: () => void }) {
  const [name, setName] = useState("");
  const [country, setCountry] = useState("");
  const [sector, setSector] = useState("");
  const [values, setValues] = useState<Record<Scheme, string>>({ ISIN: isin, LEI: "", CIK: "", TICKER: "" });
  const sectors = useInfiniteQuery(companiesQuery({ q: "", sector: "", country: "" })).data?.pages[0].sectors ?? [];
  const queryClient = useQueryClient();
  const create = useMutation({
    mutationFn: (even_so: boolean) => createCompany({
      name, country: country || null, sector: sector || null, security_id: securityId ?? null, even_so,
      identifiers: SCHEMES.filter((s) => values[s].trim()).map((scheme) => ({ scheme, value: values[scheme] })),
    }),
    // A security matched as well is a second change, so taking the creation back starts on the tab Changes.
    onSuccess: (change) => { onDone(securityId ? `${change.title} and matched the security to it.` : `${change.title}.`, securityId ? [] : [change]); return readAgain(queryClient); },
  });
  const exists = !!create.error?.message.endsWith("already exists.");
  const ready = name.trim() !== "" && SCHEMES.some((s) => values[s].trim());
  return (
    <form className="wg-edit" onSubmit={(e) => { e.preventDefault(); create.mutate(false); }}>
      <label className="wg-field">Name<input type="text" value={name} onChange={(e) => { setName(e.target.value); create.reset(); }} /></label>
      {SCHEMES.map((s) => (
        <label key={s} className="wg-field">{schemeName(s)}<input type="text" value={values[s]} onChange={(e) => { setValues({ ...values, [s]: e.target.value }); create.reset(); }} /></label>
      ))}
      <p className="muted">One identifier is enough.</p>
      <label className="wg-field">Country (optional)
        <select value={country} onChange={(e) => setCountry(e.target.value)}><option value="">Not known</option>{COUNTRY_NAMES.map((c) => <option key={c}>{c}</option>)}</select>
      </label>
      <label className="wg-field">Sector (optional)
        <select value={sector} onChange={(e) => setSector(e.target.value)}><option value="">Not known</option>{sectors.map((s) => <option key={s}>{s}</option>)}</select>
      </label>
      <Failure error={create.error} />
      <div className="wg-actions sm-actions">
        {exists
          ? <button type="button" className="wg-button" disabled={create.isPending} aria-busy={create.isPending} onClick={() => create.mutate(true)}><Icon name="Add" />Create a second one</button>
          : <button type="submit" className="wg-done" disabled={!ready || create.isPending} aria-busy={create.isPending}>{submit}</button>}
        <button type="button" className="wg-button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
