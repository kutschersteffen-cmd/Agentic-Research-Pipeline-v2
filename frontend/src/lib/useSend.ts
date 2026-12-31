import { useRef, useState } from "react";
import { useMutation, type UseMutationOptions } from "@tanstack/react-query";
import { useStableCallback } from "./useStableCallback";

type Call<Data, Vars> = {
  onSuccess?: (data: Data, vars: Vars) => void;
  onError?: (error: Error, vars: Vars) => void;
  onSettled?: (data: Data | undefined, error: Error | null, vars: Vars) => void;
};

/** `useMutation` for a form that can be sent again before the first answer came. Every press keeps its own answer: the first one that is a
 * success runs the `onSuccess` of its call, once, also when a later press has taken the place of the observer; it also ends the waiting; an error shows only when no press waits. */
export function useSend<Data, Vars>(options: UseMutationOptions<Data, Error, Vars>) {
  const base = useMutation(options);
  const [, redraw] = useState(0);
  const waiting = useRef(0);
  const completed = useRef(false);
  const last = useRef<{ data?: Data; vars?: Vars }>({});
  const settle = () => { waiting.current -= 1; redraw((n) => n + 1); };
  const mutate = useStableCallback((vars: Vars, call?: Call<Data, Vars>) => {
    if (waiting.current === 0) completed.current = false;
    waiting.current += 1;
    redraw((n) => n + 1);
    base.mutateAsync(vars).then(
      (data) => {
        last.current = { data, vars };
        const first = !completed.current;
        completed.current = true;
        settle(); // the form is no longer waiting from the first success on: its onSuccess moves on, and a press still out may answer unseen
        if (first) call?.onSuccess?.(data, vars);
        call?.onSettled?.(data, null, vars);
      },
      (error: Error) => { settle(); call?.onError?.(error, vars); call?.onSettled?.(undefined, error, vars); },
    );
  });
  const idle = waiting.current === 0 || completed.current;
  return { ...base, mutate, isPending: !idle, isError: idle && base.isError, error: idle ? base.error : null, data: base.data ?? last.current.data, variables: base.variables ?? last.current.vars };
}
