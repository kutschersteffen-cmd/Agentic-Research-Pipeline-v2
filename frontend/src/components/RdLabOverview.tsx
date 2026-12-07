import "./rdlab-overview.css";
import "../styles/rdLabOverview.css";
import { RadarChart } from "./RadarChart";
import { COMPANY_ROWS, whatTheyDid } from "../lib/radar";
import { errorDetail } from "../lib/themeLayers";
import { useRadar } from "../lib/useRadar";

/** The R&D Lab Overview's two radar cards (spec theme-radar-screen, slice 3): what is gaining momentum, who is acting on it.
 * `link` is the card's own "Open Theme Radar"; the workspace page leaves it out, its head has that button. */
export function RdLabOverview({ link = true }: { link?: boolean }) {
  const radar = useRadar();
  const themes = radar.data?.themes ?? [];
  const companies = radar.data?.companies ?? [];
  const maxStrength = 100;

  return (
    <div className="rdlab-overview">
      {radar.isError ? (
        <p className="error-text" role="alert">The radar could not be loaded: {errorDetail(radar.error)}</p>
      ) : (
        <>
          <section className="card">
            <div className="rdlab-card-head">
              <h2>What is gaining momentum</h2>
              {link && <a href="#/emergingThemes">Open Theme Radar</a>}
            </div>
            {radar.isPending ? (
              <p className="muted" role="status">Loading the radar…</p>
            ) : themes.length === 0 ? (
              <p className="muted">No scans yet.</p>
            ) : (
              <div className="rdlab-chart">
                <RadarChart themes={themes} height={236} maxLabels={10} onSelect={(id) => { window.location.hash = `#/emergingThemes/${encodeURIComponent(id)}`; }} />
              </div>
            )}
          </section>

          <section className="card">
            <h2>Who is putting money behind the rising themes</h2>
            <p className="help-text">
              Ranked by action strength: committed money (capex, orders, capacity, hiring) counts more than partnerships, and partnerships more than mentions.
              More independent sources raise the score.
            </p>
            {companies.length === 0 ? (
              <p className="muted">{radar.isPending ? "Loading the companies…" : "No company has acted on a rising theme yet."}</p>
            ) : (
              <div className="table-wrap">
                <table className="data-table rdlab-companies" aria-label="Companies by action strength">
                  <thead>
                    <tr><th>#</th><th>Company</th><th>Theme</th><th>What they did</th><th>Action strength</th><th>Sources</th></tr>
                  </thead>
                  <tbody>
                    {companies.slice(0, COMPANY_ROWS).map((c, i) => (
                      <tr key={`${c.radar_id}/${c.company_id}`}>
                        <td className="mono muted">{i + 1}</td>
                        <td><strong>{c.name}</strong></td>
                        <td className="muted">{c.theme}</td>
                        <td>{whatTheyDid(c)}</td>
                        <td className="mono"><span className="rdlab-bar" style={{ width: `${(c.action_strength / maxStrength) * 48}px` }} aria-hidden="true" />{c.action_strength}</td>
                        <td className="mono muted">{c.source_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
