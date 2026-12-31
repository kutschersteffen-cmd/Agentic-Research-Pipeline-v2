import { useQuery } from "@tanstack/react-query";
import { LoadError } from "../../../components/LoadError";
import { LEVELS } from "../../../lib/fieldRules";
import { templateQuery } from "./queries";

/** The one template of every schema: its entries, when each is needed and how it is filled. */
export function TemplateScreen() {
  const template = useQuery(templateQuery);
  if (template.isError) return <LoadError what="The template" error={template.error} />;
  return (
    <div className="swb-below"><div className="swb-chosen">
      <section className="swb-left swb-only" aria-label="Template">
        <h2>How every field is filled</h2>
        <p className="swb-line">Every schema follows this template: in Argus View, Theme Lab and Design Studio, and in the drafts ARP writes.</p>
        {template.data ? (
          <div className="wb-scroll swb-fields swb-fill" role="region" aria-label="Template" tabIndex={0}>
            <table className="plain-table" aria-label="Template">
              <thead><tr><th scope="col">Entry</th><th scope="col">Needed</th><th scope="col">How to fill it</th><th scope="col">Example</th></tr></thead>
              <tbody>{template.data.map((e) => (
                <tr key={e.name}>
                  <td>{e.name}{e.level && <span className="muted">Check rules {e.level}: {LEVELS[e.level - 1][1]}</span>}</td>
                  <td>{e.needed}</td><td>{e.how}</td><td>{e.example}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        ) : <p className="muted loading" role="status">Loading…</p>}
      </section>
    </div></div>
  );
}
