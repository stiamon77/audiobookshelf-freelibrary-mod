import { useCallback, useSyncExternalStore } from 'react'
import { type Activity, getActivity } from './api'

/**
 * One poll for all the cards on the page. It runs only while cards are shown and the tab is visible,
 * and slows down when nothing is being downloaded or the module does not answer.
 */
export type Library = Pick<
  Activity,
  'library_id' | 'admin' | 'one_card' | 'ratings' | 'stops' | 'stops_common' | 'sorts' | 'can_download' | 'can_remove' | 'pick'
>

let activity: Activity | null = null
let library: Library | null = null
let timer: ReturnType<typeof setTimeout> | null = null
let asking = false
const listeners = new Set<() => void>()
const changeListeners = new Set<() => void>()

/** The same object until something in it changes: the cards need not be drawn at every poll. */
function keepLibrary() {
  const { library_id, admin, one_card, ratings, stops, stops_common, sorts, can_download, can_remove, pick } = activity ?? {}
  const next = activity ? ({ library_id, admin, one_card, ratings, stops, stops_common, sorts, can_download, can_remove, pick } as Library) : null
  if (JSON.stringify(next) !== JSON.stringify(library)) library = next
}

async function poll() {
  let wait = 60_000
  asking = true
  if (!document.hidden) {
    const before = activity?.version
    try {
      activity = await getActivity()
      wait = activity.loading?.length || activity.queue.length ? 4_000 : 15_000
    } catch {
      activity = null
    }
    keepLibrary()
    listeners.forEach((listener) => listener())
    if (before !== undefined && activity && activity.version !== before) changeListeners.forEach((listener) => listener())
  } else {
    wait = 4_000
  }
  asking = false
  timer = listeners.size ? setTimeout(poll, wait) : null
}

/** After a command: do not wait for the next turn. */
export function pollNow() {
  if (asking || !listeners.size) return
  if (timer) clearTimeout(timer)
  timer = setTimeout(poll, 0)
}

/** Books were downloaded or deleted since the last poll. */
export const onFilesChanged = (listener: () => void) => changeListeners.add(listener)

function subscribe(listener: () => void) {
  listeners.add(listener)
  if (!asking) timer ??= setTimeout(poll, 0)
  return () => {
    listeners.delete(listener)
  }
}

/** The library of the module and what this person may do there; null for any other library. */
export const useFreeLibrary = (libraryId?: string): Library | null =>
  useSyncExternalStore(
    subscribe,
    () => (library?.library_id && library.library_id === libraryId ? library : null),
    () => null
  )

const read = (itemId?: string): number | 'queued' | null => {
  if (!activity || !itemId) return null
  const now = activity.loading?.find(({ item }) => item === itemId)
  if (now) return now.percent
  return activity.queue.includes(itemId) ? 'queued' : null
}

/** Percent while the book is being downloaded, 'queued', or null. */
export function useDownloadState(itemId?: string) {
  return useSyncExternalStore(
    subscribe,
    useCallback(() => read(itemId), [itemId]),
    () => null
  )
}

/** May this person cancel the download of the book */
export function useCanCancel(itemId: string) {
  return useSyncExternalStore(
    subscribe,
    useCallback(() => read(itemId) !== null && !!activity?.can_cancel?.includes(itemId), [itemId]),
    () => false
  )
}

/** Which of the books may be taken out of the queue, as a list that is stable between polls. */
export function useCancelable(itemIds: readonly string[]): string {
  return useSyncExternalStore(
    subscribe,
    useCallback(() => itemIds.filter((id) => read(id) !== null && activity?.can_cancel?.includes(id)).join(), [itemIds]),
    () => ''
  )
}

/** How many of the books are being downloaded or wait for it, as a list that is stable between polls. */
export function useDownloading(itemIds: readonly string[]): string {
  return useSyncExternalStore(
    subscribe,
    useCallback(() => itemIds.filter((id) => read(id) !== null).join(), [itemIds]),
    () => ''
  )
}
