import { useState, type ReactNode } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { createQueryClient } from "../src/lib/queryClient";

/** `render` inside a fresh QueryClient, for screens that read the shared queries. */
function Q({ children }: { children: ReactNode }) {
  const [client] = useState(createQueryClient);
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
export const renderWithQuery: typeof render = (ui, options) => render(ui, { wrapper: Q, ...options });
