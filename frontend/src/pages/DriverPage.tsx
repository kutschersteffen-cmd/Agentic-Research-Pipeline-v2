import "../styles/drivers.css";
import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { typedApi, unwrap } from "../api/typedClient";
import { readThemeGraph } from "../lib/useThemeGraph";
import { Field } from "../components/DriverField";
import { RdLabHead } from "../components/RdLabHead";
import { exposureShareText } from "../features/data_hub/companies/ledgerFormat";
import { BANDS, DIRECTIONS, MECHANISMS, NODE_KINDS, SCHEMES, kindText, placeText, stageLabel, throughText, versionText } from "../lib/drivers";
import { useMe } from "../lib/reviewer";
import { errorDetail } from "../lib/themeLayers";
import { graphUrl } from "../lib/themeGraphView";
import { needsOther, type Me } from "../lib/reviewKeys";
import type { S } from "../types";
import { Icon } from "../components/Icon";
import { LoadError } from "../components/LoadError";

type Link = S["DriverLink"];
type Evidence = Record<string, unknown>;

/** A quoted source: the words, then where they stand and a link to the page. */
function Quote({ source, short = false }: { source: Evidence; short?: boolean }) {
  const url = String(source.url ?? "");
  const host = (() => { try { return new URL(url).hostname; } catch { return url; } })();
  return (
    <blockquote className="drv-quote">
      {String(source.quote ?? "")}
      <cite>{String(source.location ?? "")} · <a href={url} target="_blank" rel="noreferrer">{short ? host : url}</a></cite>
    </blockquote>
  );
}

/** `#/drivers/<id>`: the driver, its links with their review, a form to propose one, and what it reaches. */
export function DriverPage({ driverId }: { driverId: string }) {
  const me = useMe();
  const detail = useQuery({
    queryKey: ["driver", driverId],
    queryFn: async () => unwrap(await typedApi.GET("/api/drivers/{driver_id}", { params: { path: { driver_id: driverId } } })),
    retry: false,
  });
  const d = detail.data;
  return (
    <div className="page scr-page drv-page">
      <RdLabHead title={d?.title ?? "Driver"}
        purpose={d ? [kindText(d.kind), placeText(d.jurisdiction), stageLabel(d.stage), d.stage_date].filter(Boolean).join(" · ") : "Loading the driver…"} />
      {detail.isPending && <p className="muted loading" role="status">Loading the driver…</p>}
      {detail.isError && <LoadError what="The driver" error={detail.error} />}
      {d && (
        <>
          {d.summary && <p className="drv-summary">{d.summary}</p>}
          <div className="drv-source"><Quote source={d.source} /></div>
          <LinksSection driverId={driverId} links={d.links} me={me} />
          <ImpactSection driverId={driverId} />
        </>
      )}
    </div>
  );
}

const targetCell = (l: Link) =>
  l.target === "node"
    ? <div className="drv-target"><a href={graphUrl(l.taxonomy_id ?? "", l.taxonomy_version ?? 0)}>{l.node_name ?? l.node_id}</a> <span className="muted">{versionText(l.taxonomy_id ?? "", l.taxonomy_version)}</span></div>
    : <div className="drv-target">{l.scheme} {l.code}{l.code_label ? <> · {l.code_label}</> : null}</div>;

function LinksSection({ driverId, links, me }: { driverId: string; links: Link[]; me: Me | null }) {
  const [adding, setAdding] = useState(false);
  return (
    <section className="drv-section">
      <h2>Links</h2>
      {links.length === 0 ? <p className="help-text">No links yet.</p> : (
        <div className="table-wrap">
          <table className="data-table stack-on-phone drv-links">
            <thead><tr><th>Target</th><th>Direction</th><th>Mechanism</th><th>Band</th><th>Rationale</th><th>Status</th></tr></thead>
            <tbody>
              {links.map((l) => (
                <tr key={l.link_id}>
                  <td data-label="Target">{targetCell(l)}</td>
                  <td data-label="Direction">{l.direction}</td>
                  <td data-label="Mechanism">{l.mechanism}</td>
                  <td data-label="Band">{l.band}</td>
                  <td data-label="Rationale"><div>{l.rationale}<Quote source={l.evidence} short /></div></td>
                  <td data-label="Status"><div>
                    <span className="drv-word">{l.status}</span>
                    {l.status === "rejected" && l.review_reason && <span className="muted"> · {l.review_reason}</span>}
                    {l.status === "proposed" && me?.role === "approver" && <Review driverId={driverId} link={l} me={me} />}
                  </div></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {me?.role !== "viewer" && (adding ? <AddLink driverId={driverId} onDone={() => setAdding(false)} /> : <p className="drv-actions"><button type="button" onClick={() => setAdding(true)}><Icon name="Add" />Add link</button></p>)}
    </section>
  );
}

/** Approve or reject one proposed link; Reject asks for a reason first. Your own proposals are disabled. */
function Review({ driverId, link, me }: { driverId: string; link: Link; me: Me }) {
  const client = useQueryClient();
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const own = needsOther(me, [link.proposed_by]);
  const decide = useMutation({
    mutationFn: async (decision: "approve" | "reject") =>
      unwrap(await typedApi.POST("/api/drivers/links/review", { body: { link_id: link.link_id, decision, reason: decision === "reject" ? reason.trim() : "" } })),
    onSuccess: async () => {
      setRejecting(false);
      await Promise.all([client.invalidateQueries({ queryKey: ["driver", driverId] }), client.invalidateQueries({ queryKey: ["driver-impact", driverId] }), client.invalidateQueries({ queryKey: ["drivers"] })]);
    },
    onError: (e) => setError(errorDetail(e)),
  });
  const run = (decision: "approve" | "reject") => { setError(null); decide.mutate(decision); };
  const title = own ? "You proposed this link" : undefined;
  return (
    <div className="drv-cell-actions">
      {rejecting ? (
        <div className="drv-reason">
          <Field label="Reason"><input type="text" value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
          <button type="button" disabled={reason.trim() === "" || decide.isPending} aria-busy={decide.isPending} onClick={() => run("reject")}><Icon name="Reject" />Confirm reject</button>
          <button type="button" className="secondary" onClick={() => setRejecting(false)}>Cancel</button>
        </div>
      ) : (
        <>
          <button type="button" disabled={own || decide.isPending} aria-busy={decide.isPending} title={title} onClick={() => run("approve")}><Icon name="Approve" />Approve</button>
          <button type="button" className="secondary" disabled={own || decide.isPending} title={title} onClick={() => setRejecting(true)}><Icon name="Reject" />Reject</button>
        </>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
    </div>
  );
}

type Version = { version: number; status?: string };

/** The `POST /api/drivers/{id}/links` fields: a node (taxonomy, version, node) or a code (scheme, code). */
function AddLink({ driverId, onDone }: { driverId: string; onDone: () => void }) {
  const client = useQueryClient();
  const [target, setTarget] = useState<"node" | "code">("node");
  const [taxonomyId, setTaxonomyId] = useState("");
  const [version, setVersion] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const taxonomies = useQuery({
    queryKey: ["driver-taxonomies"],
    queryFn: async () => [...new Set(((await api.listTaxonomies()) as { taxonomies: { taxonomy_id: string }[] }).taxonomies.map((t) => t.taxonomy_id))],
  });
  const chosen = taxonomyId || taxonomies.data?.[0] || "";
  const versions = useQuery({ queryKey: ["taxonomy-versions", chosen], queryFn: async () => (await api.listTaxonomyVersions(chosen)).versions as Version[], enabled: chosen !== "" });
  const picked = version ?? Math.max(0, ...(versions.data ?? []).map((v) => v.version));
  const graph = useQuery({
    queryKey: ["theme-graph", chosen, picked],
    queryFn: () => readThemeGraph(chosen, picked),
    enabled: target === "node" && chosen !== "" && picked > 0, retry: false,
  });
  const save = useMutation({
    mutationFn: async (f: FormData) => {
      const text = (name: string) => String(f.get(name) ?? "").trim();
      const where = target === "node" ? { taxonomy_id: chosen, version: picked, node_id: text("node_id") } : { scheme: text("scheme"), code: text("code") };
      await unwrap(await typedApi.POST("/api/drivers/{driver_id}/links", { params: { path: { driver_id: driverId } }, body: {
        target, ...where, direction: text("direction"), mechanism: text("mechanism"), band: text("band"), rationale: text("rationale"),
        evidence: { url: text("url"), quote: text("quote"), location: text("location") },
      } }));
    },
    onSuccess: async () => {
      await Promise.all([client.invalidateQueries({ queryKey: ["driver", driverId] }), client.invalidateQueries({ queryKey: ["drivers"] })]);
      onDone();
    },
    onError: (e) => setError(errorDetail(e)),
  });
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError(null);
    save.mutate(new FormData(e.currentTarget));
  };
  const nodes = (graph.data?.nodes ?? []).filter((n) => n.status !== "rejected");
  return (
    <form className="drv-form" onSubmit={submit}>
      <Field label="Target type">
        <select value={target} onChange={(e) => setTarget(e.target.value as "node" | "code")}><option value="node">node</option><option value="code">code</option></select>
      </Field>
      {target === "node" ? (
        <>
          <Field label="Taxonomy">
            <select value={chosen} onChange={(e) => { setTaxonomyId(e.target.value); setVersion(null); }}>
              {(taxonomies.data ?? []).map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </Field>
          <Field label="Version">
            <select value={picked} onChange={(e) => setVersion(Number(e.target.value))}>
              {(versions.data ?? []).map((v) => <option key={v.version} value={v.version}>v{v.version}</option>)}
            </select>
          </Field>
          <Field label="Node">
            <select key={`${chosen}/${picked}`} name="node_id" required defaultValue="">
              <option value="" disabled>Choose a node</option>
              {NODE_KINDS.map(([kind, label]) => (
                <optgroup key={kind} label={label}>
                  {nodes.filter((n) => n.kind === kind).map((n) => <option key={n.node_id} value={n.node_id}>{n.name}</option>)}
                </optgroup>
              ))}
            </select>
          </Field>
          {graph.isError && <p className="help-text drv-wide">{errorDetail(graph.error) === "no graph" ? "This version has no graph yet." : `The graph could not be loaded: ${errorDetail(graph.error)}`}</p>}
        </>
      ) : (
        <>
          <Field label="Scheme"><select name="scheme">{SCHEMES.map((s) => <option key={s} value={s}>{s}</option>)}</select></Field>
          <Field label="Code"><input name="code" required placeholder="7208.10" /></Field>
        </>
      )}
      <Field label="Direction"><select name="direction" defaultValue="positive">{DIRECTIONS.map((x) => <option key={x} value={x}>{x}</option>)}</select></Field>
      <Field label="Mechanism"><select name="mechanism" defaultValue="demand">{MECHANISMS.map((x) => <option key={x} value={x}>{x}</option>)}</select></Field>
      <Field label="Band"><select name="band" defaultValue="medium">{BANDS.map((x) => <option key={x} value={x}>{x}</option>)}</select></Field>
      <Field wide label="Rationale"><textarea name="rationale" required rows={2} /></Field>
      <Field wide label="Evidence URL"><input name="url" type="url" required placeholder="https://" /></Field>
      <Field wide label="Quote"><textarea name="quote" required rows={2} /></Field>
      <Field label="Location"><input name="location" required placeholder="Art. 2" /></Field>
      {error && <p className="error-text drv-wide" role="alert">{error}</p>}
      <p className="drv-actions drv-wide">
        <button type="submit" disabled={save.isPending} aria-busy={save.isPending}><Icon name="Save" />Save link</button>
        <button type="button" className="secondary" onClick={onDone}>Cancel</button>
      </p>
    </form>
  );
}

/** What the approved links reach: nodes along the flow edges, and the companies exposed to them. */
function ImpactSection({ driverId }: { driverId: string }) {
  const impact = useQuery({
    queryKey: ["driver-impact", driverId],
    queryFn: async () => unwrap(await typedApi.GET("/api/drivers/{driver_id}/impact", { params: { path: { driver_id: driverId } } })),
  });
  const data = impact.data;
  return (
    <section className="drv-section">
      <h2>Impact</h2>
      {impact.isPending && <p className="muted loading" role="status">Loading the impact…</p>}
      {impact.isError && <LoadError what="The impact" error={impact.error} />}
      {data && data.nodes.length === 0 && data.companies.length === 0 && <p className="help-text">No approved links yet.</p>}
      {data && (data.nodes.length > 0 || data.companies.length > 0) && (
        <>
          {data.nodes.length > 0 && <>
          <h3>Nodes</h3>
          <div className="table-wrap">
            <table className="data-table stack-on-phone">
              <thead><tr><th>Node</th><th>Theme</th><th>Step</th><th>Direction</th><th>Mechanism</th><th>Band</th></tr></thead>
              <tbody>
                {data.nodes.map((n) => (
                  <tr key={`${n.taxonomy_id}/${n.taxonomy_version}/${n.node_id}/${n.direction}`}>
                    <td data-label="Node"><a href={graphUrl(n.taxonomy_id, n.taxonomy_version)}>{n.node_name}</a></td>
                    <td data-label="Theme">{versionText(n.taxonomy_id, n.taxonomy_version)}</td>
                    <td data-label="Step">{n.step}</td><td data-label="Direction">{n.direction}</td><td data-label="Mechanism">{n.mechanism}</td><td data-label="Band">{n.band}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </>}
          <h3>Companies</h3>
          {data.companies.length === 0 ? <p className="help-text">No companies exposed to these nodes yet.</p> : (
            <div className="table-wrap">
              <table className="data-table stack-on-phone">
                <thead><tr><th>Company</th><th>Through</th><th>Direction</th><th>Band</th><th>Share</th></tr></thead>
                <tbody>
                  {data.companies.map((c) => {
                    const h = c.hits[0];
                    return (
                      <tr key={c.company_id}>
                        <td data-label="Company"><a href={`#/companies/${encodeURIComponent(c.company_id)}`}>{c.name}</a></td>
                        <td data-label="Through"><span>{throughText(h)}{c.hits.length > 1 && <span className="muted"> +{c.hits.length - 1} more</span>}</span></td>
                        <td data-label="Direction">{h.direction}</td><td data-label="Band">{h.band}</td><td data-label="Share" className="mono">{exposureShareText(h)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {data.companies_more > 0 && <p className="drv-more">{data.companies_more} more companies are not shown.</p>}
        </>
      )}
    </section>
  );
}
