import { useDeferredValue, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { votingApi, votingKeys } from "./api";
import { votesOf, type Cube, type Votes } from "./cube";
import { namesOf } from "./names";

/** The unfolded votes of a fact file, once for everything on the page that counts them. */
const unfolded = new WeakMap<Cube, Votes>();
function votesIn(cube: Cube): Votes {
  if (!unfolded.has(cube)) unfolded.set(cube, votesOf(cube));
  return unfolded.get(cube)!;
}

/** Loads all votes once; after that a change of filter needs no request. */
export function useVotes(enabled = true) {
  const cube = useQuery({ queryKey: votingKeys.cube, queryFn: votingApi.cube, staleTime: 5 * 60_000, enabled });
  const guidelines = useQuery({ queryKey: votingKeys.guidelines, queryFn: votingApi.guidelines, staleTime: Infinity, enabled });
  // Deferred: the widgets are drawn in slices, so the app answers clicks while the votes are counted for the first time.
  const loaded = useDeferredValue(cube.data);
  const votes = useMemo(() => loaded && votesIn(loaded), [loaded]);
  const names = useMemo(() => votes && guidelines.data && namesOf(votes, guidelines.data), [votes, guidelines.data]);
  return { votes, names, error: cube.error ?? guidelines.error, retry: () => { void cube.refetch(); void guidelines.refetch(); } };
}
