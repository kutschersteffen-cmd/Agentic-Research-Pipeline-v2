import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { errorDetail } from "../lib/barrier";
import { testLine } from "../lib/argusProfiles";
import type { ArgusProfileTestView } from "../types";

/** The "Test it" button of one profile and its last test, next to the default profile's. Polls every 5 s while a test runs. */
export function ArgusProfileTest({ name, defaultName, disabled, unsaved }: { name: string; defaultName: string; disabled: boolean; unsaved: boolean }) {
  const [view, setView] = useState<ArgusProfileTestView | null>(null);
  const [error, setError] = useState("");
  const running = view?.profile?.status === "running";
  const refresh = useCallback(() => api.getArgusProfileTest(name).then(setView, (e: Error) => setError(errorDetail(e))), [name]);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => void refresh(), 5000);
    return () => clearInterval(timer);
  }, [running, refresh]);

  const start = async () => {
    setError("");
    try {
      const test = await api.startArgusProfileTest(name);
      setView((v) => ({ profile: test, standard: v?.standard ?? null }));
    } catch (e) {
      setError(errorDetail(e as Error));
    }
  };

  return (
    <div className="argus-profile-test">
      <button type="button" className="secondary" disabled={disabled || running || unsaved} title={unsaved ? "Save first." : undefined} onClick={() => void start()}>
        Test it
      </button>
      {error && <p className="error-text" role="alert">{error}</p>}
      {view && (
        <>
          <p className="muted" role="status">{testLine(view.profile)}</p>
          {name !== defaultName && <p className="muted">{testLine(view.standard, defaultName)}</p>}
        </>
      )}
    </div>
  );
}
