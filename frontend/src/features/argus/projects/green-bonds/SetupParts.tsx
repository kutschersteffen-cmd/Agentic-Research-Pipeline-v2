import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { projectApi, projectKeys } from "../../../../lib/argusProjects";
import type { HeldBond } from "../../../../types";
import { SearchList } from "../SearchList";
import type { SetupDraft } from "../setupDraft";
import { heldText } from "./figures";
import { useBonds } from "./useGreenBonds";
import "./greenBonds.css";
import { Icon } from "../../../../components/Icon";
import { LoadError } from "../../../../components/LoadError";

const ROWS = 200; // a portfolio of government bonds holds thousands; the search finds the others
const issuerOf = (b: HeldBond) => b.issuer ?? "Issuer not in the register";

function PickedBonds({ picked, disabled, onRemove }: { picked: { id: string; bond: HeldBond | undefined }[]; disabled: boolean; onRemove: (id: string) => void }) {
  return (
    <SearchList label="Picked bonds" items={picked} text={({ id, bond }) => (bond ? `${bond.name} ${bond.issuer ?? ""} ${bond.isin ?? ""}` : id)}>
      {(shown) => (
        <table className="plain-table">
          <thead><tr><th scope="col">Bond</th><th scope="col" className="aprj-wide-only">Issuer</th><th scope="col" className="gbo-num">Held</th><th scope="col"><span className="visually-hidden">Remove</span></th></tr></thead>
          <tbody>
            {shown.map(({ id, bond }) => (
              <tr key={id}>
                <td>{bond?.name ?? id}</td>
                <td className="aprj-wide-only">{bond && issuerOf(bond)}</td>
                <td className="mono gbo-num">{bond && heldText(bond.held_eur)}</td>
                <td>{!disabled && <button type="button" className="btn-ghost" aria-label={`Remove ${bond?.name ?? id}`} onClick={() => onRemove(id)}><Icon name="Remove" />Remove</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </SearchList>
  );
}

function BondsOnOffer({ offer, picked, onToggle }: { offer: HeldBond[]; picked: string[]; onToggle: (id: string) => void }) {
  const [portfolio, setPortfolio] = useState("");
  const portfolios = [...new Map(offer.flatMap((b) => b.portfolios.map((p) => [p.id, p.name] as const)))].sort((a, b) => a[1].localeCompare(b[1]));
  const items = portfolio ? offer.filter((b) => b.portfolios.some((p) => p.id === portfolio)) : offer;
  if (offer.length === 0) return <p className="muted">No portfolio in ARP holds a bond.</p>;
  return (
    <>
      {portfolios.length > 1 && (
        <label className="field-label aprj-add-kind">
          Portfolio
          <select value={portfolio} onChange={(e) => setPortfolio(e.target.value)}>
            <option value="">All portfolios</option>
            {portfolios.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        </label>
      )}
      <SearchList label="Bonds held" items={items} text={(b) => `${b.name} ${b.issuer ?? ""} ${b.isin ?? ""}`}>
        {(shown) => (
          <>
            <table className="plain-table aprj-ticks">
              <thead><tr><th scope="col">Bond</th><th scope="col" className="aprj-wide-only">Issuer</th><th scope="col" className="gbo-num">Held</th></tr></thead>
              <tbody>
                {shown.slice(0, ROWS).map((b) => (
                  <tr key={b.security_id}>
                    <td><label><input type="checkbox" checked={picked.includes(b.security_id)} onChange={() => onToggle(b.security_id)} /> {b.name}</label></td>
                    <td className="aprj-wide-only">{issuerOf(b)}</td>
                    <td className="mono gbo-num">{heldText(b.held_eur)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {shown.length > ROWS && <p className="muted">The first {ROWS} of {shown.length.toLocaleString("en")} bonds. Search to find the others.</p>}
          </>
        )}
      </SearchList>
    </>
  );
}

/** Setup → Bonds: the bonds held in any portfolio, to pick from. Their issuers join the project's companies when Setup is saved. */
export function BondsPart({ draft, disabled }: { draft: SetupDraft; disabled: boolean }) {
  const id = draft.project.project_id;
  const offer = useQuery({ queryKey: [...projectKeys.bonds(id), "on-offer"], queryFn: () => projectApi.bondsOnOffer(id), staleTime: 300_000 });
  const stored = useBonds(draft.project); // a picked bond that was sold since is no longer on offer
  const picked = draft.own.bonds;
  const known = new Map([...(stored.data ?? []), ...(offer.data ?? [])].map((b) => [b.security_id, b as HeldBond]));
  const toggle = (bond: string) => draft.editOwn({ bonds: picked.includes(bond) ? picked.filter((b) => b !== bond) : [...picked, bond] });
  return (
    <>
      <p className="muted">ARP has no green label for bonds yet. Pick the ones to follow.</p>
      {picked.length > 0 && <PickedBonds picked={picked.map((b) => ({ id: b, bond: known.get(b) }))} disabled={disabled} onRemove={toggle} />}
      {offer.isError && <LoadError what="The bonds" error={offer.error} />}
      {offer.isPending && <p className="muted loading" role="status">Loading…</p>}
      {!disabled && offer.data && <BondsOnOffer offer={offer.data} picked={picked} onToggle={toggle} />}
    </>
  );
}

/** Setup → Report due: from when a report counts as missing. */
export function ReportDuePart({ draft, disabled }: { draft: SetupDraft; disabled: boolean }) {
  const [typed, setTyped] = useState<string | null>(null); // what stands in the field while it is no number of months
  const change = (text: string) => {
    const months = Number(text);
    const valid = Number.isInteger(months) && months >= 1 && months <= 24;
    setTyped(valid ? null : text);
    if (valid) draft.editOwn({ report_due_months: months });
  };
  return (
    <label className="field-label gbo-due">
      Months after the issuer's year end
      <input type="number" min={1} max={24} step={1} disabled={disabled} value={typed ?? draft.own.report_due_months} onChange={(e) => change(e.target.value)} onBlur={() => setTyped(null)} />
    </label>
  );
}
