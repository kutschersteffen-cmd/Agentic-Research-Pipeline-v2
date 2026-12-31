import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import { READY_MADE, dashboardsQuery, deleteDashboard, isReadyMade, opened, saveDashboard, type OpenDashboard } from "./dashboards";
import { titleOf } from "./widgets";
import { Icon } from "../../../components/Icon";
import { failedLine, lastError } from "../../../lib/storing";

/** Saves the open dashboard under a name. The name decides which saved dashboard it is: a new name makes a new one. */
export function SaveDashboardPanel({ dashboard, onOpen, onClose }: { dashboard: OpenDashboard; onOpen: (dashboard: OpenDashboard) => void; onClose: () => void }) {
  const [name, setName] = useState(isReadyMade(dashboard.name) ? `My ${dashboard.name.toLowerCase()}` : dashboard.name);
  const [deleting, setDeleting] = useState(false);
  const queryClient = useQueryClient();
  const saved = useQuery(dashboardsQuery).data ?? [];
  const same = saved.find((d) => d.name === name.trim());
  const reload = () => queryClient.invalidateQueries({ queryKey: dashboardsQuery.queryKey });
  const save = useMutation({
    mutationFn: async () => {
      const document = { id: same?.id ?? crypto.randomUUID(), name: name.trim(), widgets: dashboard.widgets.map((w) => ({ ...w, title: titleOf(w) })) };
      await saveDashboard(document);
      await reload();
      return document;
    },
    onSuccess: (document) => onOpen(opened(document)),
  });
  const remove = useMutation({
    mutationFn: async (id: string) => {
      await deleteDashboard(id);
      await reload();
    },
    onSuccess: () => { onOpen(opened(READY_MADE[0])); onClose(); },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  const taken = isReadyMade(name.trim());
  const failure = lastError(save, remove);
  return (
    <SidePanel title="Save dashboard" tab="Dashboard" onClose={onClose}>
      <form className="wg-edit" onSubmit={submit}>
        <label className="wg-field">Name of the dashboard
          <input type="text" value={name} maxLength={200} required onChange={(e) => { setName(e.target.value); save.reset(); }} />
        </label>
        <p className="muted">
          {`Saves the ${dashboard.widgets.length} widgets with their charts, titles and widths for everybody. The portfolio is not part of it, so it works for every portfolio.`}
        </p>
        {taken && <p className="error-text" role="alert">A ready-made dashboard has this name. Choose another one.</p>}
        {same && !save.isSuccess && <p className="muted">{`This replaces the saved dashboard "${same.name}".`}</p>}
        <button type="submit" className="wg-done" disabled={save.isPending || taken || !name.trim()} aria-busy={save.isPending}><Icon name="Save" />Save dashboard</button>
        {save.isSuccess && <p role="status">{`Saved as "${save.data.name}". You find it under My dashboards.`}</p>}
        {failure && <p className="error-text" role="alert">{failedLine(failure, (e) => `That did not work. ${detailOf(e)}`)}</p>}
        {dashboard.id && !deleting && <button type="button" className="wg-button" onClick={() => setDeleting(true)}><Icon name="Remove" />Delete this dashboard</button>}
        {dashboard.id && deleting && (
          <>
            <p>{`Delete "${dashboard.name}" for everybody?`}</p>
            <div className="wg-actions">
              <button type="button" className="wg-button" disabled={remove.isPending} aria-busy={remove.isPending} onClick={() => remove.mutate(dashboard.id!)}><Icon name="Remove" />Delete</button>
              <button type="button" className="wg-button" onClick={() => setDeleting(false)}>Keep</button>
            </div>
          </>
        )}
      </form>
    </SidePanel>
  );
}
