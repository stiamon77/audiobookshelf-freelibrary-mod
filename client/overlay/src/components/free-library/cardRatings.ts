import { useCallback, useSyncExternalStore } from 'react'
import { type CardRating, getCardRatings } from './api'

/** Ratings of the cards on the screen: asked for together, not one by one. */
const known = new Map<string, CardRating | null>()
const waiting = new Set<string>()
const listeners = new Set<() => void>()
let timer: ReturnType<typeof setTimeout> | null = null

async function flush() {
  timer = null
  const items = [...waiting].slice(0, 200)
  items.forEach((item) => waiting.delete(item))
  if (waiting.size) timer = setTimeout(flush, 50)
  try {
    const found = await getCardRatings(items)
    items.forEach((item) => known.set(item, found[item] ?? null))
    listeners.forEach((listener) => listener())
  } catch {
    // no stars then; the card asks again when it is shown next time
  }
}

/** After somebody rated a book, all its recordings have a new average. */
export const forgetCardRatings = () => known.clear()

export function useCardRating(itemId: string | null): CardRating | null {
  const subscribe = useCallback(
    (listener: () => void) => {
      listeners.add(listener)
      if (itemId && !known.has(itemId)) {
        waiting.add(itemId)
        timer ??= setTimeout(flush, 50)
      }
      return () => {
        listeners.delete(listener)
      }
    },
    [itemId]
  )
  return useSyncExternalStore(
    subscribe,
    () => (itemId ? (known.get(itemId) ?? null) : null),
    () => null
  )
}
