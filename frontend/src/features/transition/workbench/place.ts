import { createContext, useContext, useEffect, type RefObject } from "react";
import { useNavigate } from "react-router-dom";
import { schemaPath } from "../../../lib/schemaAddress";
import { useLeaveQuestion } from "../../../lib/useLeaveQuestion";
import { useStableCallback } from "../../../lib/useStableCallback";

// The screens of one schema stand on a page, where the address says which one is shown, or in a window (`SchemaModal`), which keeps that itself.

/** The other screens of a schema; "" is the list of its fields. */
export type Part = "" | "rules" | "test" | "release" | "versions";

/** What a screen of a schema hands to the next one with `go`: what to show or open first, a message, or that the schema was made just now, so its
 * page takes the focus from the button that is gone. `forRelease`: the release waits for this rule or field, so saving it leads back there. */
export interface Arrival { fieldId?: string; ruleId?: string; edit?: boolean; note?: string; made?: boolean; forRelease?: boolean }

/** Asks before `then` when input would be lost. */
export type Ask = (then: () => void) => void;

export interface Place {
  go: (part: Part, arrival?: Arrival) => void;
  arrival: Arrival;
  /** The question of the screen that is shown, while it holds input that is not saved. */
  leaving: RefObject<Ask | null>;
}

/** Null on the page. */
export const WindowPlace = createContext<Place | null>(null);

/** Goes to another screen of the same schema. With input that is not saved the question comes first. */
export function useGo(schemaId: string): Place["go"] {
  const inWindow = useContext(WindowPlace);
  const navigate = useNavigate();
  return inWindow?.go ?? ((part, arrival) => void navigate(part ? `${schemaPath(schemaId)}/${part}` : schemaPath(schemaId), { state: arrival ?? null }));
}

/** `useLeaveQuestion` that a window asks too, before it closes or shows another screen. */
export function useSchemaLeave(unsaved: boolean, dropAll: () => void) {
  const { ask, question } = useLeaveQuestion(unsaved, dropAll);
  const drop = useStableCallback(dropAll);
  const leaving = useContext(WindowPlace)?.leaving;
  useEffect(() => {
    if (!leaving || !unsaved) return;
    leaving.current = (then) => ask(() => { drop(); then(); });
    return () => { leaving.current = null; };
  }, [leaving, unsaved, ask, drop]);
  return { ask, question };
}
