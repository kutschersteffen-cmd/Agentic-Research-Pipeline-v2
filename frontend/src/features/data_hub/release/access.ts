import { useMe } from "../../../lib/reviewer";

/** What the signed-in person may do with data states. The server decides; this only hides buttons that it would refuse. */
export function useHubAccess() {
  const me = useMe();
  return {
    mayPrepare: !!me && me.role !== "viewer",
    /** An approver decides what somebody else asked for, and their own only with `approves_own`. */
    mayDecide: (askedBy: string | null) => me?.role === "approver" && (!!me.approves_own || me.name !== askedBy),
    decidesAlone: !!me?.approves_own,
  };
}
