import { useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { Modal } from "../../../components/ui/Modal";
import { schemaHref } from "../../../lib/schemaAddress";
import { WindowPlace, type Arrival, type Ask, type Part, type Place } from "./place";
import { useLatest } from "./queries";
import { SchemaView } from "./SchemaView";
import "./workbench.css";

/** The screens of one schema over another page, the same as in the Schema Workbench. The address of the page stays. */
export function SchemaModal({ schemaId, onClose }: { schemaId: string; onClose: () => void }) {
  const [{ part, arrival }, setShown] = useState<{ part: Part; arrival: Arrival }>({ part: "", arrival: {} });
  const leaving = useRef<Ask | null>(null);
  const name = useLatest(schemaId).data?.name;
  const row = useQuery({ queryKey: ["schema-overview"], queryFn: () => api.schemasOverview() }).data?.find((r) => r.schema_id === schemaId);
  const place = useMemo<Place>(() => {
    const show = (next: Part, handed: Arrival = {}) => setShown({ part: next, arrival: handed });
    return { arrival, leaving, go: (next, handed) => (leaving.current ? leaving.current(() => show(next, handed)) : show(next, handed)) };
  }, [arrival]);
  const close = () => (leaving.current ? leaving.current(onClose) : onClose());
  return (
    <Modal wide title={name ?? "Schema"} onAskClose={close} onClose={onClose} tools={<a className="swb-to-page" href={`${schemaHref(schemaId)}${part && `/${part}`}`}>Open in Schema Workbench</a>}>
      <div className="swb swb-modal">
        <div className="swb-below"><div className="swb-chosen">
          <WindowPlace.Provider value={place}><SchemaView schemaId={schemaId} part={part || undefined} row={row} /></WindowPlace.Provider>
        </div></div>
      </div>
    </Modal>
  );
}
