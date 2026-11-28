/**
 * Shared single-flight & TTL query cache for frontend API reads (M5 Feature F34).
 * Deduplicates concurrent in-flight requests and immediately evicts failed promises so retries run fresh.
 */

type CacheEntry<T> = {
  value: T;
  expiresAt: number;
};

const resolvedCache = new Map<string, CacheEntry<unknown>>();
const inFlight = new Map<string, Promise<unknown>>();

export async function cachedQuery<T>(
  key: string,
  fetcher: () => Promise<T>,
  ttlMs = 15_000,
): Promise<T> {
  const now = Date.now();
  const hit = resolvedCache.get(key);
  if (hit && hit.expiresAt > now) {
    return hit.value as T;
  }

  const pending = inFlight.get(key);
  if (pending) {
    return pending as Promise<T>;
  }

  const promise = Promise.resolve()
    .then(() => fetcher())
    .then((value) => {
      inFlight.delete(key);
      if (ttlMs > 0) {
        resolvedCache.set(key, { value, expiresAt: Date.now() + ttlMs });
      }
      return value;
    })
    .catch((err) => {
      inFlight.delete(key);
      resolvedCache.delete(key);
      throw err;
    });

  inFlight.set(key, promise);
  return promise;
}

export function invalidateQuery(keyOrPrefix: string): void {
  for (const k of [...resolvedCache.keys()]) {
    if (k === keyOrPrefix || k.startsWith(keyOrPrefix)) {
      resolvedCache.delete(k);
    }
  }
  for (const k of [...inFlight.keys()]) {
    if (k === keyOrPrefix || k.startsWith(keyOrPrefix)) {
      inFlight.delete(k);
    }
  }
}

export function clearQueryCache(): void {
  resolvedCache.clear();
  inFlight.clear();
}

export function queryCacheStats(): { cached: number; inFlight: number } {
  return { cached: resolvedCache.size, inFlight: inFlight.size };
}

export type QueryCacheInstance = {
  getOrFetch: <T>(key: string, fetcher: () => Promise<T>, ttlMs?: number) => Promise<T>;
  invalidate: (keyPrefix?: string) => void;
  clear: () => void;
  stats: () => { cached: number; inFlight: number };
};

export function createQueryCache(defaultTtlMs = 15_000): QueryCacheInstance {
  const localResolved = new Map<string, CacheEntry<unknown>>();
  const localInFlight = new Map<string, Promise<unknown>>();

  const getOrFetch = async <T>(key: string, fetcher: () => Promise<T>, ttlMs = defaultTtlMs): Promise<T> => {
    const now = Date.now();
    const hit = localResolved.get(key);
    if (hit && hit.expiresAt > now) {
      return hit.value as T;
    }
    const pending = localInFlight.get(key);
    if (pending) {
      return pending as Promise<T>;
    }
    const promise = Promise.resolve()
      .then(() => fetcher())
      .then((value) => {
        localInFlight.delete(key);
        if (ttlMs > 0) {
          localResolved.set(key, { value, expiresAt: Date.now() + ttlMs });
        }
        return value;
      })
      .catch((err) => {
        localInFlight.delete(key);
        localResolved.delete(key);
        throw err;
      });
    localInFlight.set(key, promise);
    return promise;
  };

  const invalidate = (keyPrefix?: string): void => {
    if (!keyPrefix) {
      localResolved.clear();
      localInFlight.clear();
      return;
    }
    for (const k of [...localResolved.keys()]) {
      if (k === keyPrefix || k.startsWith(keyPrefix)) localResolved.delete(k);
    }
    for (const k of [...localInFlight.keys()]) {
      if (k === keyPrefix || k.startsWith(keyPrefix)) localInFlight.delete(k);
    }
  };

  return {
    getOrFetch,
    invalidate,
    clear: () => invalidate(),
    stats: () => ({ cached: localResolved.size, inFlight: localInFlight.size }),
  };
}
