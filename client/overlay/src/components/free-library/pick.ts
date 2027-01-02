import { useSyncExternalStore } from 'react'

export const LENGTHS = ['1', '5', '10', '20', 'more'] as const
export const HAS = ['sound', 'text', 'here'] as const
export const MINE = ['new', 'begun', 'done'] as const
export const RATINGS = [9, 8, 7] as const

/** A narrator or a genre */
export interface Named {
  id: number
  name: string
}

/** What has been chosen in "Choose books". Conditions of one kind widen the choice, different kinds narrow it. */
export interface Pick {
  len: (typeof LENGTHS)[number][]
  has: (typeof HAS)[number][]
  mine: (typeof MINE)[number][]
  rating: (typeof RATINGS)[number] | null
  voice: Named[]
  genre: Named[]
}

/** How many books every condition would leave, and the narrators and genres to choose from */
export interface PickCounts {
  total: number
  len: Record<string, number>
  has: Record<string, number>
  mine: Record<string, number>
  /** null: the catalog has no ratings */
  rating: Record<string, number> | null
  voice: (Named & { n: number; on?: boolean })[]
  genre: (Named & { n: number; on?: boolean })[]
}

export const NOTHING: Pick = { len: [], has: [], mine: [], rating: null, voice: [], genre: [] }

/** Kept for the tab, a choice for every library: back from a book the shelf is the same. */
let picks: Record<string, Pick> | null = null
let open = false
const listeners = new Set<() => void>()
const KEY = 'freeLibraryPick'

function load() {
  if (picks) return picks
  picks = {}
  try {
    for (const [id, pick] of Object.entries(JSON.parse(sessionStorage.getItem(KEY) ?? '{}'))) picks[id] = { ...NOTHING, ...(pick as Pick) }
  } catch {
    // not allowed here: then until the page is loaded again
  }
  return picks
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function setPick(libraryId: string, pick: Pick) {
  picks = { ...load(), [libraryId]: pick }
  try {
    sessionStorage.setItem(KEY, JSON.stringify(picks))
  } catch {
    // see above
  }
  listeners.forEach((listener) => listener())
}

export const usePick = (libraryId?: string): Pick =>
  useSyncExternalStore(
    subscribe,
    () => load()[libraryId ?? ''] ?? NOTHING,
    () => NOTHING
  )

export function setPickOpen(now: boolean) {
  open = now
  listeners.forEach((listener) => listener())
}

export const usePickOpen = () =>
  useSyncExternalStore(
    subscribe,
    () => open,
    () => false
  )

export const countPicked = (pick: Pick) => pick.len.length + pick.has.length + pick.mine.length + pick.voice.length + pick.genre.length + (pick.rating ? 1 : 0)

/** For the address of the shelf; empty: nothing is chosen */
export function pickParam(pick: Pick): string {
  if (!countPicked(pick)) return ''
  const { len, has, mine, rating, voice, genre } = pick
  return JSON.stringify({
    ...(len.length && { len }),
    ...(has.length && { has }),
    ...(mine.length && { mine }),
    ...(rating && { rating }),
    ...(voice.length && { voice: voice.map(({ id }) => id) }),
    ...(genre.length && { genre: genre.map(({ id }) => id) })
  })
}

export const usePickParam = (libraryId?: string) => pickParam(usePick(libraryId))

const without = <T>(list: T[], value: T) => list.filter((x) => x !== value)
/** Press a condition: it is chosen, or not any more */
export function toggle<K extends 'len' | 'has' | 'mine'>(pick: Pick, kind: K, value: Pick[K][number]): Pick {
  const list = pick[kind] as Pick[K][number][]
  return { ...pick, [kind]: list.includes(value) ? without(list, value) : [...list, value] }
}
export const toggleNamed = (pick: Pick, kind: 'voice' | 'genre', { id, name }: Named): Pick => ({
  ...pick,
  [kind]: pick[kind].some((x) => x.id === id) ? pick[kind].filter((x) => x.id !== id) : [...pick[kind], { id, name }]
})
