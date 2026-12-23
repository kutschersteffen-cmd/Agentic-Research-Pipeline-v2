import { useMe } from "../../../lib/reviewer";

/** Analysts and approvers change a project; a viewer sees every page without the buttons that change something. */
export const useCanEdit = () => (useMe()?.role ?? "viewer") !== "viewer";
