import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { paletteStyle, type PaletteName } from "../../../components/charts/palettes";
import { SidePanel } from "../../../components/workbench/SidePanel";
import { detailOf } from "../../../lib/board";
import { exportWidgets, type ExportFormat, type ExportWidget } from "./exportFile";
import { Icon } from "../../../components/Icon";

const FORMATS: { id: ExportFormat; label: string }[] = [
  { id: "xlsx", label: "Excel (.xlsx), table and chart" },
  { id: "pptx", label: "PowerPoint (.pptx), one slide per widget" },
  { id: "pdf", label: "PDF" },
  { id: "csv", label: "CSV (.csv), figures only" },
];

/** What can go into the file: one widget or several, under the title of the file. */
export type ExportChoice = { label: string; title: string; widgets: () => ExportWidget[] };

export function ExportPanel({ choices, palette, onClose }: { choices: ExportChoice[]; palette: PaletteName; onClose: () => void }) {
  const [chosen, setChosen] = useState(0);
  const [format, setFormat] = useState<ExportFormat>("xlsx");
  const file = useMutation({
    mutationFn: ({ title, widgets }: ExportChoice) => exportWidgets(title, widgets(), format, paletteStyle(palette)),
  });
  return (
    <SidePanel title="Export" tab="Export" onClose={onClose}>
      <form className="wg-edit" onSubmit={(e) => { e.preventDefault(); file.mutate(choices[chosen]); }}>
        <label className="wg-field">What
          <select value={chosen} onChange={(e) => { setChosen(Number(e.target.value)); file.reset(); }}>
            {choices.map((c, i) => <option key={c.label} value={i}>{c.label}</option>)}
          </select>
        </label>
        <label className="wg-field">Format
          <select value={format} onChange={(e) => { setFormat(e.target.value as ExportFormat); file.reset(); }}>
            {FORMATS.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}
          </select>
        </label>
        <button type="submit" className="wg-done" disabled={file.isPending} aria-busy={file.isPending}><Icon name="Add" />Create file</button>
        {file.isSuccess && <p role="status">The file is ready. You find it in your downloads.</p>}
        {file.isError && <p className="error-text" role="alert">{`The file could not be created. ${detailOf(file.error)}`}</p>}
      </form>
    </SidePanel>
  );
}
