interface CacheEntry<T> {
  data: T
  updatedAt: number
}

const store = new Map<string, CacheEntry<unknown>>()

export function getCached<T>(key: string, maxAgeMs = 120_000): T | null {
  const entry = store.get(key)
  if (!entry) return null
  if (Date.now() - entry.updatedAt > maxAgeMs) {
    store.delete(key)
    return null
  }
  return entry.data as T
}

export function setCached<T>(key: string, data: T): void {
  store.set(key, { data, updatedAt: Date.now() })
}

export function invalidateCache(...prefixes: string[]): void {
  if (prefixes.length === 0) {
    store.clear()
    return
  }
  for (const key of store.keys()) {
    if (prefixes.some((p) => key.startsWith(p))) {
      store.delete(key)
    }
  }
}
