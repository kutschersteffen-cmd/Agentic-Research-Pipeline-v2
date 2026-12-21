import { useCallback, useEffect, useRef, useState } from "react";
import { typedApi } from "../api/typedClient";
import type { components } from "../api/schema.gen";

// Step 1–2 Theme Lab workspace state (AC-1, AC-21): persisted in Postgres `app_documents`
// via `/api/rd-lab/workspaces/{taxonomy_id}` with optimistic locking, falling back to
// localStorage while a theme is still an unsaved pre-creation draft (`id === null`).

export const SOURCES = ["IEA", "IRENA", "EU Taxonomy", "HS", "Theme catalog", "Filings", "News"] as const;
export const ROLES = ["Core", "Upstream", "Downstream"] as const;

export type SetupValues = {
  sources: string[];
  graph: boolean;
  roles: string[];
  depth: number;
  descoped_activity_ids: string[];
  universe_source_id: string | null;
  regions_excluded: string[];
  sectors_excluded: string[];
  market_cap_min_usd_m: number | null;
  market_cap_max_usd_m: number | null;
  data_rules: Record<string, unknown>[];
};

const DEFAULT_SETUP: SetupValues = {
  sources: ["Theme catalog", "Filings", "News"],
  graph: true,
  roles: ["Core", "Upstream", "Downstream"],
  depth: 2,
  descoped_activity_ids: [],
  universe_source_id: null,
  regions_excluded: [],
  sectors_excluded: [],
  market_cap_min_usd_m: null,
  market_cap_max_usd_m: null,
  data_rules: [],
};

type WorkspaceDto = components["schemas"]["ThemeWorkspace"];

const key = (id: string | null) => `arp.themeSetup.${id ?? "new"}`;

function read(id: string | null): SetupValues {
  try {
    return { ...DEFAULT_SETUP, ...JSON.parse(localStorage.getItem(key(id)) ?? "{}") };
  } catch {
    return DEFAULT_SETUP;
  }
}

function writeLocal(id: string | null, next: SetupValues) {
  try {
    localStorage.setItem(key(id), JSON.stringify(next));
  } catch {
    /* storage blocked: the choice lasts while the page is open */
  }
}

function fromWorkspace(ws: WorkspaceDto): SetupValues {
  return {
    sources: ws.sources ?? [...DEFAULT_SETUP.sources],
    graph: ws.graph_enabled ?? true,
    roles: ws.roles ?? [...DEFAULT_SETUP.roles],
    depth: ws.depth ?? 2,
    descoped_activity_ids: ws.descoped_activity_ids ?? [],
    universe_source_id: ws.universe_source_id ?? null,
    regions_excluded: ws.regions_excluded ?? [],
    sectors_excluded: ws.sectors_excluded ?? [],
    market_cap_min_usd_m: ws.market_cap_min_usd_m ?? null,
    market_cap_max_usd_m: ws.market_cap_max_usd_m ?? null,
    data_rules: (ws.data_rules as Record<string, unknown>[] | undefined) ?? [],
  };
}

/** Server-persisted workspace settings for a taxonomy (optimistically locked on `expected_version`),
 * with localStorage fallback for unsaved pre-draft setups (`id === null`). */
export function useThemeSetup(id: string | null) {
  const [values, setValues] = useState<SetupValues>(() => read(id));
  const [version, setVersion] = useState<number>(0);
  const [synced, setSynced] = useState<boolean>(false);
  const [conflict, setConflict] = useState<string | null>(null);
  const versionRef = useRef<number>(0);

  const loadRemote = useCallback(async () => {
    if (!id) return;
    const res = await typedApi.GET("/api/rd-lab/workspaces/{taxonomy_id}", {
      params: { path: { taxonomy_id: id } },
    });
    if (res.data) {
      const next = fromWorkspace(res.data);
      const nextVersion = res.data.version ?? 0;
      versionRef.current = nextVersion;
      setVersion(nextVersion);
      setSynced(true);
      setConflict(null);
      if (nextVersion > 0) {
        setValues(next);
        writeLocal(id, next);
      }
    }
  }, [id]);

  useEffect(() => {
    let active = true;
    if (!id) return;
    void (async () => {
      try {
        const res = await typedApi.GET("/api/rd-lab/workspaces/{taxonomy_id}", {
          params: { path: { taxonomy_id: id } },
        });
        if (!active || !res.data) return;
        const nextVersion = res.data.version ?? 0;
        versionRef.current = nextVersion;
        setVersion(nextVersion);
        setSynced(true);
        if (nextVersion > 0) {
          const next = fromWorkspace(res.data);
          setValues(next);
          writeLocal(id, next);
        }
      } catch {
        /* offline or test harness without workspace endpoint keeps local state */
      }
    })();
    return () => {
      active = false;
    };
  }, [id]);

  const change = useCallback(
    (patch: Partial<SetupValues>) => {
      setValues((v) => {
        const next = { ...v, ...patch };
        writeLocal(id, next);
        if (id) {
          void (async () => {
            try {
              const res = await typedApi.PUT("/api/rd-lab/workspaces/{taxonomy_id}", {
                params: { path: { taxonomy_id: id } },
                body: {
                  expected_version: versionRef.current,
                  sources: next.sources,
                  graph_enabled: next.graph,
                  roles: next.roles,
                  depth: next.depth,
                  descoped_activity_ids: next.descoped_activity_ids,
                  universe_source_id: next.universe_source_id,
                  regions_excluded: next.regions_excluded,
                  sectors_excluded: next.sectors_excluded,
                  market_cap_min_usd_m: next.market_cap_min_usd_m,
                  market_cap_max_usd_m: next.market_cap_max_usd_m,
                  data_rules: next.data_rules,
                  lifecycle_state: "draft",
                  taxonomy_version: 1,
                  reuse_cached_filings: true,
                  thesis_text: "",
                },
              });
              if (res.data) {
                const savedVersion = res.data.version ?? versionRef.current + 1;
                versionRef.current = savedVersion;
                setVersion(savedVersion);
                setSynced(true);
                setConflict(null);
              } else if (res.response.status === 409) {
                // A ratified workspace says it must be forked first; any other conflict is a stale version.
                const detail = (res.error as { detail?: unknown } | undefined)?.detail;
                setConflict(typeof detail === "string" && detail.includes("fork") ? detail : "Workspace was modified in another session. Reload to sync the latest version.");
              }
            } catch {
              /* network error leaves local edits intact */
            }
          })();
        }
        return next;
      });
    },
    [id],
  );

  const keepAs = useCallback(
    (newId: string) => {
      writeLocal(newId, values);
    },
    [values],
  );

  return { values, change, keepAs, version, synced, conflict, reload: loadRemote };
}
