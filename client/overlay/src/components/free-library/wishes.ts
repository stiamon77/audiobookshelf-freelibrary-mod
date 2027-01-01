import { useCallback, useEffect, useSyncExternalStore } from 'react'
import { onFilesChanged, pollNow, useFreeLibrary } from './activity'
import { getWishes, type WishedBook, type Wishes } from './api'

/** The list "Want to listen" while its page is open; elsewhere the cards say nothing about the night. */
let wishes: Wishes | null = null
const listeners = new Set<() => void>()
let reload: (() => void) | null = null
onFilesChanged(() => reload?.())

function put(next: Wishes | null) {
  wishes = next
  listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

/** For the page of a playlist: the list, if it is this playlist. `books` changes when something was added, removed or moved. */
export function useWishList(playlistId: string, libraryId: string, books: string) {
  const ours = !!useFreeLibrary(libraryId)
  const list = useSyncExternalStore(
    subscribe,
    () => wishes,
    () => null
  )
  const load = useCallback(async () => {
    const next = await getWishes().catch(() => null)
    put(next?.playlist === playlistId ? next : null)
    pollNow()
  }, [playlistId])

  const going = !!list && Object.values(list.items).some(({ state }) => state === 'loading' || state === 'queued')
  useEffect(() => {
    if (!ours) return
    const first = setTimeout(load, 300) // after the move has been saved
    const timer = setInterval(() => !document.hidden && load(), going ? 4000 : 60_000)
    return () => {
      clearTimeout(first)
      clearInterval(timer)
    }
  }, [books, going, load, ours])
  useEffect(() => {
    reload = load
    return () => {
      reload = null
      put(null)
    }
  }, [load])
  return ours ? { list, load } : { list: null, load }
}

/** One book of the list */
export const useWished = (itemId: string): WishedBook | null =>
  useSyncExternalStore(
    subscribe,
    () => wishes?.items[itemId] ?? null,
    () => null
  )

export const nightPlanned = () => !!wishes?.next
