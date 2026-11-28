import { createContext, createElement, useContext, useMemo, useState, type ReactNode } from "react";
import { resolveActiveMandate, type MandateOption } from "../lib/clientOverlay.ts";

const DEFAULT_MANDATES: MandateOption[] = [
  { mandate_id: "house", label: "House Truth (All Portfolios)", kind: "house", aum_eur: 0 },
  { mandate_id: "nordic_sovereign", label: "Nordic Sovereign Mandate", kind: "client", aum_eur: 0 },
  { mandate_id: "uk_db", label: "UK DB Pension Mandate", kind: "client", aum_eur: 0 },
];

type MandateContextValue = {
  mandates: MandateOption[];
  activeMandate: MandateOption;
  setMandateId: (id: string) => void;
  setMandates: (items: MandateOption[]) => void;
};

const MandateContext = createContext<MandateContextValue | null>(null);

export function MandateProvider({ children }: { children: ReactNode }) {
  const [mandates, setMandates] = useState<MandateOption[]>(DEFAULT_MANDATES);
  const [selectedId, setSelectedId] = useState<string>("house");

  const value = useMemo<MandateContextValue>(
    () => ({
      mandates,
      activeMandate: resolveActiveMandate(mandates, selectedId),
      setMandateId: setSelectedId,
      setMandates,
    }),
    [mandates, selectedId],
  );

  return createElement(MandateContext.Provider, { value }, children);
}

export function useMandate(): MandateContextValue {
  const ctx = useContext(MandateContext);
  if (!ctx) {
    return {
      mandates: DEFAULT_MANDATES,
      activeMandate: DEFAULT_MANDATES[0],
      setMandateId: () => {},
      setMandates: () => {},
    };
  }
  return ctx;
}
