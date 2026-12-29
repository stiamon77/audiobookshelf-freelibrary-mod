import { useLocale } from 'next-intl'
import { useCallback, useMemo, useSyncExternalStore } from 'react'
import { getItem, type ItemInfo } from './api'
import { forgetCardRatings } from './cardRatings'

/** What the module knows about the open book, shared by the parts of its page. */
interface Entry {
  info: ItemInfo | null
  listeners: Set<() => void>
  timer: ReturnType<typeof setInterval> | null
}

const entries = new Map<string, Entry>()

function put(key: string, info: ItemInfo | null) {
  const entry = entries.get(key)
  if (!entry) return
  entry.info = info
  entry.listeners.forEach((listener) => listener())
}

export function useItemInfo(itemId: string) {
  const locale = useLocale()
  const key = `${locale} ${itemId}`

  const subscribe = useCallback(
    (listener: () => void) => {
      const entry = entries.get(key) ?? { info: null, listeners: new Set(), timer: null }
      entries.set(key, entry)
      const load = () =>
        getItem(itemId, locale)
          .then((info) => put(key, info))
          .catch(() => {})
      if (!entry.listeners.size) {
        load()
        entry.timer = setInterval(() => {
          if (!document.hidden && entry.info && entry.info.state !== 'audio') load()
        }, 4000)
      }
      entry.listeners.add(listener)
      return () => {
        entry.listeners.delete(listener)
        if (entry.listeners.size) return
        if (entry.timer) clearInterval(entry.timer)
        entries.delete(key)
      }
    },
    [itemId, key, locale]
  )
  const info = useSyncExternalStore(
    subscribe,
    () => entries.get(key)?.info ?? null,
    () => null
  )
  /** Runs a command that answers with fresh information. */
  const run = useCallback(
    async (command: (lang: string) => Promise<ItemInfo | null>) => {
      put(key, await command(locale))
      forgetCardRatings()
    },
    [key, locale]
  )
  return useMemo(() => ({ info, run }), [info, run])
}
