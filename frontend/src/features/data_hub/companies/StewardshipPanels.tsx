import { useMutation } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../../api/typedClient";
import { Fold } from "../../../components/workbench/Fold";
import { Icon } from "../../../components/Icon";
import { apiMessage } from "../../../lib/apiError";
import { briefFileName } from "../../../lib/issuer360";
import type { S } from "../../../types";
import { dateText } from "./companyStewardship";
import { GAP } from "../../../lib/gap";

type Room = S["WarRoom"];

const word = (s: string) => { const w = s.replace(/_/g, " "); return w.charAt(0).toUpperCase() + w.slice(1); };

/** The briefing is a Markdown file made on the server; it is saved as the browser downloads any file. */
async function downloadBrief(companyId: string, issuerName: string) {
  const text = unwrap(await typedApi.GET("/api/stewardship/issuers/{company_uuid}/brief", { params: { path: { company_uuid: companyId } }, parseAs: "text" }));
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = briefFileName(issuerName);
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** The card `Programmes`: each programme the company is in, with its state, and the `Stage gap briefing`. */
export function Programmes({ companyId, room }: { companyId: string; room: Room }) {
  const brief = useMutation({ mutationFn: () => downloadBrief(companyId, room.issuer_name) });
  const programmes = room.programmes.filter((p) => p.status !== "none");
  return (
    <section className="st-programmes-card" data-box="card" aria-label="Programmes">
      <h3>Programmes</h3>
      {programmes.length === 0 ? <p className="muted">Not in a programme.</p> : <ul className="st-plain">{programmes.map((p) => <li key={p.programme_id}>{p.label}{GAP}{word(p.status)}</li>)}</ul>}
      <button type="button" className="secondary" disabled={brief.isPending} aria-busy={brief.isPending} onClick={() => brief.mutate()}><Icon name="Download" />Stage gap briefing</button>
      {brief.isError && <p className="error-text" role="alert">The briefing could not be made: {apiMessage(brief.error)}</p>}
    </section>
  );
}

/** The assessments by level and the barriers of the sector, each in a closed fold. */
export function VoiceAndBarriers({ room }: { room: Room }) {
  const { voice_assessments: voice, sector_barriers: sector } = room;
  return (
    <>
      <Fold title="VOICE assessments" end={voice.length || undefined}>
        {voice.length === 0 ? <p className="muted">None yet.</p> : (
          <div className="scroll-box">
            <table className="co-table st-plain">
              <thead><tr><th scope="col">Level</th><th scope="col">Validation</th><th scope="col">Date</th><th scope="col">Assessed by</th></tr></thead>
              <tbody>{voice.map((v) => <tr key={v.assessment_id}><td>L{v.influence_level}</td><td>{word(v.validation_status)}</td><td className="mono">{dateText(v.assessment_date)}</td><td>{v.assessed_by}</td></tr>)}</tbody>
            </table>
          </div>
        )}
      </Fold>
      <Fold title="Sector barriers" end={sector.barriers.length || undefined}>
        {sector.barriers.length === 0 ? <p className="muted">None yet.</p> : (
          <div className="scroll-box">
            <table className="co-table st-plain">
              <thead><tr><th scope="col">Region</th><th scope="col">Category</th><th scope="col">Criterion</th><th scope="col">Rating</th></tr></thead>
              <tbody>{sector.barriers.map((b, i) => <tr key={i}><td>{b.region}</td><td>{b.category}</td><td>{b.criterion}</td><td>{b.rating}</td></tr>)}</tbody>
            </table>
          </div>
        )}
      </Fold>
    </>
  );
}
