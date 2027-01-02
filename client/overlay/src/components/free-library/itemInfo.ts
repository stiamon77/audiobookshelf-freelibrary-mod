import { useLocale } from 'next-intl'
import { useCallback, useMemo, useSyncExternalStore } from 'react'
import { getItem, type ItemInfo } from './api'
import { onFilesChanged, pollNow } from './activity'
import { refreshCards } from './cards'

/** What the module knows about the open book, shared by the parts of its page. */
interface Entry {
  info: ItemInfo | null
  listeners: Set<() => void>
  timer: ReturnType<typeof setInterval> | null
  /** commands so far: an answer to a question asked before the last one is out of date */
  turn: number
}

const entries = new Map<string, Entry>()
const reloads = new Map<string, () => void>()

function put(key: string, info: ItemInfo | null) {
  const entry = entries.get(key)
  if (!entry) return
  entry.info = info
  entry.listeners.forEach((listener) => listener())
}

/** Files were downloaded or deleted, maybe from the menu of the book: ask again. */
onFilesChanged(() => reloads.forEach((reload) => reload()))

export function useItemInfo(itemId: string) {
  const locale = useLocale()
  const key = `${locale} ${itemId}`

  const subscribe = useCallback(
    (listener: () => void) => {
      const entry = entries.get(key) ?? { info: null, listeners: new Set(), timer: null, turn: 0 }
      entries.set(key, entry)
      const load = () => {
        const { turn } = entry
        return getItem(itemId, locale)
          .then((info) => turn === entry.turn && put(key, info))
          .catch(() => {})
      }
      if (!entry.listeners.size) {
        load()
        reloads.set(key, load)
        entry.timer = setInterval(() => {
          if (
            !document.hidden &&
            entry.info &&
            (!['audio', 'own', 'text'].includes(entry.info.state) || ['queued', 'loading'].includes(entry.info.text?.state ?? ''))
          )
            load()
        }, 4000)
      }
      entry.listeners.add(listener)
      return () => {
        entry.listeners.delete(listener)
        if (entry.listeners.size) return
        if (entry.timer) clearInterval(entry.timer)
        entries.delete(key)
        reloads.delete(key)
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
      const info = await command(locale)
      const entry = entries.get(key)
      if (entry) entry.turn++
      put(key, info)
      refreshCards()
      pollNow()
    },
    [key, locale]
  )
  return useMemo(() => ({ info, run }), [info, run])
}

/** While only the stand-in is on the server, its size would mislead: the real one, or null when the files are here. */
export function useAwaySize(itemId: string) {
  const { info } = useItemInfo(itemId)
  if (info?.state === 'text') return info.text && info.text.state !== 'here' ? info.text.size : null
  return info && ['stub', 'queued', 'loading'].includes(info.state) ? info.size : null
}
