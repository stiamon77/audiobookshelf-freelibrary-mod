import { useCallback, useSyncExternalStore } from 'react'
import { type Activity, getActivity } from './api'

/**
 * One poll for all the cards on the page. It runs only while cards are shown and the tab is visible,
 * and slows down when nothing is being downloaded or the module does not answer.
 */
let activity: Activity | null = null
let timer: ReturnType<typeof setTimeout> | null = null
const listeners = new Set<() => void>()

async function poll() {
  let wait = 60_000
  if (!document.hidden) {
    try {
      activity = await getActivity()
      wait = activity.current || activity.queue.length ? 4_000 : 15_000
    } catch {
      activity = null
    }
    listeners.forEach((listener) => listener())
  } else {
    wait = 4_000
  }
  timer = listeners.size ? setTimeout(poll, wait) : null
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  timer ??= setTimeout(poll, 0)
  return () => {
    listeners.delete(listener)
  }
}

/** The library of the module, if ratings are switched on. */
export const useRatedLibrary = () =>
  useSyncExternalStore(
    subscribe,
    () => (activity?.ratings ? activity.library_id : null),
    () => null
  )

/** Percent while the book is being downloaded, 'queued', or null. */
export function useDownloadState(itemId?: string): number | 'queued' | null {
  const read = useCallback(() => {
    if (!activity || !itemId) return null
    if (activity.current?.item === itemId) return activity.current.percent
    return activity.queue.includes(itemId) ? 'queued' : null
  }, [itemId])
  return useSyncExternalStore(subscribe, read, () => null)
}
