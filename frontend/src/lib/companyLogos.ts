import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { typedApi, unwrap } from "../api/typedClient";
import type { S } from "../types";

type Logo = S["CompanyLogo"];
type Waiting = { company: string; resolve: (logo: Logo | null) => void; reject: (error: unknown) => void };

const MOMENT_MS = 30;
const MOST_PER_REQUEST = 100;
const NEAR = "200px";

let waiting: Waiting[] = [];

async function send(asked: Waiting[]) {
  try {
    const { logos } = unwrap(await typedApi.POST("/api/company-logos/query", { body: { companies: asked.map((a) => a.company) } }));
    asked.forEach((a) => a.resolve(logos[a.company] ?? null));
  } catch (error) {
    asked.forEach((a) => a.reject(error));
  }
}

function sendAll() {
  const all = waiting;
  waiting = [];
  for (let at = 0; at < all.length; at += MOST_PER_REQUEST) void send(all.slice(at, at + MOST_PER_REQUEST));
}

/** The logo of one company, or null; asks for those of one moment in one request. */
const askFor = (company: string) => new Promise<Logo | null>((resolve, reject) => {
  if (waiting.length === 0) setTimeout(sendAll, MOMENT_MS);
  waiting.push({ company, resolve, reject });
});

const onNear = new WeakMap<Element, (near: boolean) => void>();
let watcher: IntersectionObserver | undefined;

/** One observer for all tiles. `scrollMargin` counts the 200 px in a list that scrolls in its own window too. */
function watch(tile: Element, tell: (near: boolean) => void): () => void {
  if (typeof IntersectionObserver === "undefined") return () => {};
  watcher ??= new IntersectionObserver((entries) => entries.forEach((e) => onNear.get(e.target)?.(e.isIntersecting)), { rootMargin: NEAR, scrollMargin: NEAR });
  onNear.set(tile, tell);
  watcher.observe(tile);
  return () => watcher!.unobserve(tile);
}

/** The logo of a company, asked for once its tile is on the screen or close to it. `logo` is undefined until the answer is there, and
 * null without one. An answer stays as long as the app is open; after a failed request the company is asked for again when its tile comes into view again. */
export function useCompanyLogo(company: string | undefined) {
  const tile = useRef<HTMLSpanElement>(null);
  const [near, setNear] = useState(false);
  useEffect(() => (company ? watch(tile.current!, setNear) : undefined), [company]);
  const { data, isError } = useQuery({
    queryKey: ["company-logo", company],
    queryFn: () => askFor(company!),
    enabled: near && !!company,
    staleTime: "static",
    gcTime: Infinity,
    retry: false,
  });
  return { tile, logo: !company || isError ? null : data };
}
