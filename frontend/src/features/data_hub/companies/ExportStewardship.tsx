import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import type { S } from "../../../types";
import { exportStewardship } from "./api";
import "./companyPanel.css";
import { Icon } from "../../../components/Icon";
import { apiMessage } from "../../../lib/apiError";

type Part = S["ExportRequest"]["parts"][number];
type Format = S["ExportRequest"]["format"];
type Choice = { parts: [part: Part, label: string, ticked: boolean][]; formats: [format: Format, label: string][] };

const NAMES: Choice["parts"][number] = ["names", "Names of contact persons", false];
const PAGE: Choice = {
  parts: [["objectives", "Objectives, steps and promises", true], ["interactions", "Interactions since 2024", true], ["votes", "Votes with our reasons", true], NAMES],
  formats: [["docx", "Word"], ["pdf", "PDF"], ["pptx", "PowerPoint"], ["xlsx", "Excel"]],
};
const CONTACT: Choice = {
  parts: [["points", "Points discussed and answers", true], ["followed", "What followed", true], ["notes", "Internal notes, word for word", false], NAMES],
  formats: [["docx", "Word"], ["pdf", "PDF"]],
};

type Props = { companyId: string; name: string; contact?: { id: string; date: string | null }; onCancel: () => void };

/** The panel behind `Export` (spec company-stewardship-page, slice 3): the Stewardship page, or one contact, as a file. */
export function ExportStewardship({ companyId, name, contact, onCancel }: Props) {
  const { parts, formats } = contact ? CONTACT : PAGE;
  const [chosen, setChosen] = useState(() => parts.filter(([, , ticked]) => ticked).map(([part]) => part));
  const [format, setFormat] = useState<Format>("docx");
  const file = contact ? [name, "contact", contact.date].filter(Boolean).join(" ") : `${name} stewardship`;
  const download = useMutation({ mutationFn: () => exportStewardship(companyId, { format, parts: chosen, contact_id: contact?.id }, `${file}.${format}`) });
  const toggle = (part: Part) => setChosen(chosen.includes(part) ? chosen.filter((p) => p !== part) : [...chosen, part]);
  return (
    <form className="co-form" onSubmit={(e) => { e.preventDefault(); download.mutate(); }}>
      <fieldset className="co-stack">
        <legend>What</legend>
        {parts.map(([part, label]) => <label key={part}><input type="checkbox" checked={chosen.includes(part)} onChange={() => toggle(part)} />{label}</label>)}
      </fieldset>
      <p className="muted">Names inside texts are not removed.</p>
      <fieldset>
        <legend>Format</legend>
        {formats.map(([id, label]) => <label key={id}><input type="radio" name="format" checked={format === id} onChange={() => setFormat(id)} />{label}</label>)}
      </fieldset>
      {download.isError && <p className="error-text" role="alert">{apiMessage(download.error)}</p>}
      <div className="row-actions">
        <button type="submit" disabled={download.isPending || !chosen.some((p) => p !== "names")} aria-busy={download.isPending}><Icon name="Download" />Download</button>
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
