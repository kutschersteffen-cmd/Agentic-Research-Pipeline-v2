import { useQueries, useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import { visibleDossiers } from "../lib/dossiers";
import { themesInProgress } from "../lib/themesInProgress";
import type { Dossier, Taxonomy } from "../types";

/** The R&D Lab Overview's list of every theme in progress: dossiers first, then taxonomies no dossier links to (spec rd-lab-stepper D9). */
export function ThemesInProgress() {
  const list = useQuery({ queryKey: ["dossiers"], queryFn: () => api.listDossiers().then((r) => r.items) });
  const taxonomies = useQuery({ queryKey: ["taxonomies"], queryFn: async () => (await api.listTaxonomies()).taxonomies as Taxonomy[] });
  const active = visibleDossiers(list.data ?? [], false);
  const dossiers = useQueries({ queries: active.map((d) => ({ queryKey: ["dossier", d.dossier_id], queryFn: () => api.getDossier(d.dossier_id) })) });
  const loaded = dossiers.filter((q) => q.data).map((q) => q.data as Dossier);
  const linked = new Set(loaded.map((d) => d.taxonomy_id));
  const own = (taxonomies.data ?? []).filter((t) => !linked.has(t.taxonomy_id));
  // A ratified taxonomy's row reads its schema step whatever its graph holds, so only drafts need the graph.
  const graphs = useQueries({
    queries: own.map((t) => ({
      enabled: t.status === "draft",
      queryKey: ["theme-graph", t.taxonomy_id, t.version],
      queryFn: async () => unwrap(await typedApi.GET("/api/theme-graph/{taxonomy_id}/{version}", { params: { path: { taxonomy_id: t.taxonomy_id!, version: t.version } } })),
      retry: false,
    })),
  });

  const pending = list.isPending || taxonomies.isPending || dossiers.some((q) => q.isPending) || graphs.some((q) => q.isLoading);
  const failed = list.isError || taxonomies.isError;
  const byId = Object.fromEntries(own.map((t, i) => [t.taxonomy_id!, graphs[i].data ?? null]));
  const rows = pending || failed ? [] : themesInProgress(loaded, taxonomies.data ?? [], byId);

  return (
    <section className="rdlab-progress" aria-labelledby="themes-in-progress">
      <div className="rdlab-card-head">
        <h2 id="themes-in-progress">Themes in progress</h2>
        <a href="#/taxonomy/new">New theme →</a>
      </div>
      {failed && <p className="error-text" role="alert">The themes could not be loaded.</p>}
      {pending && !failed && <p className="muted" role="status">Loading the themes…</p>}
      {!pending && !failed && rows.length === 0 && <p className="muted">No themes in progress. Start one with New theme, or promote a Theme Radar candidate.</p>}
      {rows.length > 0 && (
        <table>
          <thead>
            <tr><th scope="col">Theme</th><th scope="col">Step</th><th scope="col">Waiting on</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.href}>
                <td data-label="Theme"><a href={r.href}>{r.name}</a></td>
                <td data-label="Step">{r.step}</td>
                <td data-label="Waiting on">{r.waitingOn}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
