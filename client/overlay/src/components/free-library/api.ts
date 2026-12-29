import { request, send } from '@/app/(main)/settings/free-library/freeLibraryApi'

export type StopKind = 'book' | 'author' | 'narrator' | 'genre'

export interface StopEntry {
  kind: StopKind
  id: number
  name: string
}

export interface Mark {
  mine: number
  average: number | null
  votes: number
}

export interface ItemInfo {
  state: 'audio' | 'stub' | 'queued' | 'loading'
  place: number
  current: { done: number; total: number; eta: number | null } | null
  error: string | null
  /** bytes on the disk, or how much there is to download */
  size: number
  can_download: boolean
  can_remove: boolean
  community: { rating: number; votes: number } | null
  book: Mark | null
  voice: Mark | null
  hide: StopEntry[]
}

export interface Voice {
  item: string
  narrators: string[]
  seconds: number | null
  /** given for the asked recording and for those in another language */
  lang: string | null
}

/** community, this server */
export type CardRating = [number | null, number | null]

export interface StopLists {
  enabled: boolean
  admin: boolean
  mine: StopEntry[]
  common: StopEntry[] | null
  hidden: number
  hidden_common: number | null
  blocked: boolean
  busy: boolean
}

export interface Activity {
  library_id: string | null
  ratings: boolean
  queue: string[]
  current: { item: string; percent: number } | null
}

const query = (params: Record<string, string>) => new URLSearchParams(params).toString()

/** null: not a book of the Free Library */
export const getItem = (id: string, lang: string) => request<ItemInfo | null>(`my/item?${query({ id, lang })}`)
export const getVoices = (item: string) => request<Voice[]>(`my/voices?${query({ item })}`)
export const getCardRatings = (items: string[]) => send<Record<string, CardRating>>('my/ratings', { items })
export const getActivity = () => request<Activity>('my/active')
export const getStops = () => request<StopLists>('my/stops')
export const searchStops = (q: string, lang: string) => request<StopEntry[]>(`my/search?${query({ q, lang })}`)
export const rate = (item: string, kind: 'book' | 'voice', value: number, lang: string) => send<ItemInfo | null>('my/rate', { item, kind, value, lang })
export const download = (item: string, lang: string) => send<ItemInfo | null>('my/download', { item, lang })
export const removeFiles = (item: string, lang: string) => send<ItemInfo | null>('my/remove', { item, lang })
export const setStop = (entry: StopEntry, on: boolean, common: boolean, lang: string) =>
  send<StopLists>('my/stop', { kind: entry.kind, id: entry.id, on, common, lang })

/** Books get hidden within a second or two; wait for it, so that the next page is already right. */
export async function waitForStops(): Promise<StopLists> {
  let lists = await getStops()
  for (let i = 0; lists.busy && i < 40; i++) {
    await new Promise((resolve) => setTimeout(resolve, 500))
    lists = await getStops()
  }
  return lists
}
