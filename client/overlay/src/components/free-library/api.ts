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

export interface CardInfo {
  /** community, this server */
  rating: [number | null, number | null]
  /** the files are on the server */
  audio: boolean
  size: number
}

export type HideKind = 'book' | 'author'

export interface FilesResult {
  done: number
  /** left alone, somebody listens to them */
  playing: number
}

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
  stops: boolean
  can_download: boolean
  can_remove: boolean
  /** another number when a book was downloaded or its files deleted */
  version: number
  queue: string[]
  current: { item: string; percent: number } | null
}

const query = (params: Record<string, string>) => new URLSearchParams(params).toString()

/** null: not a book of the Free Library */
export const getItem = (id: string, lang: string) => request<ItemInfo | null>(`my/item?${query({ id, lang })}`)
export const getVoices = (item: string) => request<Voice[]>(`my/voices?${query({ item })}`)
export const getCards = (items: string[]) => send<Record<string, CardInfo>>('my/cards', { items })
export const getActivity = () => request<Activity>('my/active')
export interface ModVersion {
  version: string
  /** a newer version of the module, if there is one */
  latest: string | null
  /** versions of Audiobookshelf that have a build of the module; missing until the first check */
  servers?: string[] | null
  admin: boolean
}

export const getModVersion = () => request<ModVersion>('my/version')
export const getStops = () => request<StopLists>('my/stops')
export const searchStops = (q: string, lang: string) => request<StopEntry[]>(`my/search?${query({ q, lang })}`)
export const rate = (item: string, kind: 'book' | 'voice', value: number, lang: string) => send<ItemInfo | null>('my/rate', { item, kind, value, lang })
export const download = (items: string[]) => send<FilesResult>('my/download', { items })
export const removeFiles = (items: string[]) => send<FilesResult>('my/remove', { items })
/** Answers with the items that are hidden now. */
export const hideBooks = (items: string[], kinds: HideKind[]) => send<string[]>('my/hide', { items, kinds })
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
