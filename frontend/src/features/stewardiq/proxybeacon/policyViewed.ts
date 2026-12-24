import { useSyncExternalStore } from "react";
import { HOUSE, type VotingPolicy } from "./policies";

// The policy a person looks at (spec proxy-desk-rules-builder): a choice per browser, by name, house policy by default.
// It changes only what the screens show; only a release changes the house policy.

const KEY = "arp.proxydesk.viewing";
const listeners = new Set<() => void>();
let memory = "";

function read(): string {
  try { return localStorage.getItem(KEY) ?? ""; } catch { return memory; }
}

export function setViewedPolicy(name: string): void {
  memory = name === HOUSE ? "" : name;
  try { if (memory) localStorage.setItem(KEY, memory); else localStorage.removeItem(KEY); } catch { /* storage blocked: it holds for this visit */ }
  listeners.forEach((l) => l());
}

const subscribe = (l: () => void) => { listeners.add(l); return () => void listeners.delete(l); };

/** The name of the policy being viewed; the house policy when none was chosen. */
export const useViewedPolicyName = (): string => useSyncExternalStore(subscribe, read) || HOUSE;

/** The policy of that name among `policies` (the house policy, which comes first, when it is gone). */
export const viewedPolicy = (policies: VotingPolicy[], name: string): VotingPolicy => policies.find((p) => p.name.toLowerCase() === name.toLowerCase()) ?? policies[0];
