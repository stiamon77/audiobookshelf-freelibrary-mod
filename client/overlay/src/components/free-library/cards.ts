import { useCallback, useMemo, useSyncExternalStore } from 'react'
import { onFilesChanged } from './activity'
import { type CardInfo, getCards } from './api'

/** What the module knows about the cards on the screen: asked for together, not one by one. */
const known = new Map<string, CardInfo | null>()
const shown = new Map<string, Set<() => void>>()
const waiting = new Set<string>()
let timer: ReturnType<typeof setTimeout> | null = null
let changes = 0

async function flush() {
  timer = null
  const items = [...waiting].slice(0, 200)
  items.forEach((item) => waiting.delete(item))
  if (waiting.size) timer = setTimeout(flush, 50)
  try {
    const found = await getCards(items)
    items.forEach((item) => known.set(item, found[item] ?? null))
    changes++
    new Set(items.flatMap((item) => [...(shown.get(item) ?? [])])).forEach((listener) => listener())
  } catch {
    // no stars and no icon then; the card asks again when it is shown next time
  }
}

function ask(item: string) {
  waiting.add(item)
  timer ??= setTimeout(flush, 50)
}

/** Something changed: the cards on the screen ask again and keep the old answer until the new one is here. */
export function refreshCards() {
  for (const item of known.keys()) if (!shown.has(item)) known.delete(item)
  for (const item of shown.keys()) ask(item)
}
onFilesChanged(refreshCards)

function show(item: string, listener: () => void) {
  const listeners = shown.get(item) ?? new Set()
  shown.set(item, listeners.add(listener))
  if (!known.has(item)) ask(item)
  return () => {
    listeners.delete(listener)
    if (!listeners.size) shown.delete(item)
  }
}

export function useCard(itemId: string | null): CardInfo | null {
  return useSyncExternalStore(
    useCallback((listener: () => void) => (itemId ? show(itemId, listener) : () => {}), [itemId]),
    () => (itemId ? (known.get(itemId) ?? null) : null),
    () => null
  )
}

/** The same for several books; books of other libraries are left out. */
export function useCards(itemIds: readonly string[]): { id: string; card: CardInfo }[] {
  const version = useSyncExternalStore(
    useCallback(
      (listener: () => void) => {
        const stops = itemIds.map((id) => show(id, listener))
        return () => stops.forEach((stop) => stop())
      },
      [itemIds]
    ),
    () => changes,
    () => 0
  )
  return useMemo(
    () =>
      itemIds.flatMap((id) => {
        const card = known.get(id)
        return card ? [{ id, card }] : []
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the answers live outside of React
    [itemIds, version]
  )
}
