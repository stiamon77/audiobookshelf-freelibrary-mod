import { request, send } from '@/app/(main)/settings/free-library/freeLibraryApi'
import type { LibraryItem } from '@/types/api'
import type { PickCounts } from './pick'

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

export type TextState = 'here' | 'away' | 'queued' | 'loading'

export interface BookText {
  state: TextState
  size: number | null
  pages: number | null
  percent: number
  error: string | null
  can_load: boolean
  can_remove: boolean
  /** all recordings that have this very text */
  cards: { item: string; state: TextState; format: string | null }[]
}

export interface ItemInfo {
  /** own: somebody has put the book here himself, its files are not the module's business */
  state: 'audio' | 'stub' | 'queued' | 'loading' | 'own' | 'text'
  /** the text of the book, in the language of the recording; null: there is none. state 'text' above: there is only this */
  text: BookText | null
  place: number
  /** the administrator has paused all the downloads; modules before 0.19 cannot */
  paused?: boolean
  current: { done: number; total: number; speed: number; eta: number | null } | null
  error: string | null
  /** bytes on the disk, or how much there is to download */
  size: number
  can_cancel: boolean
  can_download: boolean
  can_remove: boolean
  community: { rating: number; votes: number } | null
  book: Mark | null
  voice: Mark | null
  hide: StopEntry[]
  /** from the outermost series to the one the book stands in, and its number there */
  series: { names: string[]; num: number | null }[]
  /** on the list "Want to listen"; modules before 0.17 do not know it */
  wish?: boolean
  /** when the next night of downloads begins, seconds since 1970 */
  wish_at?: number | null
}

export interface WishedBook {
  state: ItemInfo['state']
  size: number
  percent: number | null
  error: string | null
}

/** The playlist "Want to listen" */
export interface Wishes {
  playlist: string | null
  next: number | null
  items: Record<string, WishedBook>
  /** how many of them are not on the server, and their size */
  left: number
  size: number
  can_download: boolean
}

/** A series with the ones inside it. `items` are the books that stand in it directly. */
export interface SeriesNode {
  id?: string
  name: string
  count: number
  items: LibraryItem[]
  series: SeriesNode[]
}

export interface SeriesPlace {
  tree: SeriesNode
  /** the ways to it from the outermost series; a series may be part of several */
  above: { id?: string; name: string }[][]
}

export interface Voice {
  item: string
  /** the main recording of its book: for this person, for all listeners */
  main: [boolean, boolean]
  /** all votes for all recordings of these narrators on this server */
  rating: { average: number; votes: number } | null
  /** ratings are switched on */
  rated: boolean
  /** only a text, nobody reads it aloud */
  text: boolean
  sound: 'here' | 'away' | null
  narrators: string[]
  seconds: number | null
  /** given for the asked recording and for those in another language */
  lang: string | null
}

export interface CardInfo {
  /** the same for all recordings of a book */
  book: number
  /** how many recordings of this book the person may see */
  voices: number
  /** the main one of them: for this person, for all listeners */
  main: [boolean, boolean]
  /** community; the book and the recording on this server */
  rating: [number | null, number | null, number | null]
  /** the files are on the server; null: a book somebody has put here himself */
  audio: boolean | null
  /** can it be listened to: at once, after a download, or not at all */
  sound: 'here' | 'away' | null
  /** can the book be read, and is the text on the server */
  text: 'here' | 'away' | null
  size: number
  narrators: string[]
  /** id and name, the narrower ones first */
  genres: [number, string][]
  wish?: boolean
}

/** On the shelves the module has picked: why the book is here */
export interface WhyHere {
  /** the title of a book the listener liked */
  like?: string
  /** the main reason; modules before 0.16 do not tell it */
  why?: 'readers' | 'author' | 'traits' | 'words' | 'genre' | 'top'
  fresh?: 'series' | 'author' | 'voice' | 'narrator' | 'like'
  name?: string
}

export type RatingSort = 'community' | 'book' | 'voice'

export type HideKind = 'book' | 'author' | 'narrator' | `genre:${number}`

export interface FilesResult {
  done: number
  /** left alone, somebody listens to them */
  playing: number
}

export interface StopLists {
  enabled: boolean
  /** which of the lists this person may use */
  own: boolean
  common_on: boolean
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
  admin: boolean
  /** a book with several recordings stands on the shelves once */
  one_card: boolean
  /** books of the queue that this person may take out of it */
  can_cancel: string[]
  ratings: boolean
  /** this person may use a stop list of his own */
  stops: boolean
  /** and the common one */
  stops_common: boolean
  /** ratings the shelf can be sorted by */
  sorts: RatingSort[]
  can_download: boolean
  can_remove: boolean
  /** the shelf can be narrowed by the panel "Choose books"; modules before 0.20 do not tell it */
  pick?: boolean
  /** another number when a book was downloaded or its files deleted */
  version: number
  queue: string[]
  loading: { item: string; percent: number }[]
}

const query = (params: Record<string, string>) => new URLSearchParams(params).toString()

/** null: not a book of the Free Library */
export const getItem = (id: string, lang: string) => request<ItemInfo | null>(`my/item?${query({ id, lang })}`)
export const getVoices = (item: string) => request<Voice[]>(`my/voices?${query({ item })}`)
export const getCards = (items: string[]) => send<Record<string, CardInfo>>('my/cards', { items })
/** { author: average of the books, by the community and by this server } */
export const getAuthors = () => request<Record<string, [number | null, number | null]>>('my/authors')
/** Books like this one, as cards */
export const getSimilar = (item: string) => send<LibraryItem[]>('my/similar', { item })
export const getActivity = () => request<Activity>('my/active')
export interface ModVersion {
  version: string
  /** what is new in this version and in the newer one */
  notes?: { en?: string; ru?: string } | null
  latest_notes?: { en?: string; ru?: string } | null
  /** a newer version of the module, if there is one */
  latest: string | null
  /** versions of Audiobookshelf that have a build of the module; missing until the first check */
  servers?: string[] | null
  admin: boolean
}

export const getModVersion = () => request<ModVersion>('my/version')
/** path: the address of the shelf; find: what has been typed to find a narrator or a genre */
export const getPickCounts = (path: string, find: { voice: string; genre: string }, lang: string) => send<PickCounts>('my/pick', { path, find, lang })
export const getStops = () => request<StopLists>('my/stops')
export const searchStops = (q: string, lang: string) => request<StopEntry[]>(`my/search?${query({ q, lang })}`)
export const rate = (item: string, kind: 'book' | 'voice', value: number, lang: string) => send<ItemInfo | null>('my/rate', { item, kind, value, lang })
export const download = (items: string[]) => send<FilesResult>('my/download', { items })
export const textCommand = (item: string, command: 'load' | 'cancel' | 'remove', lang: string) => send<ItemInfo | null>('my/text', { item, do: command, lang })
export const getWishes = () => request<Wishes>('my/wishes')
export const setWish = (items: string[], on: boolean, lang: string) => send<Wishes>('my/wish', { items, on, lang })
export const cancelDownload = (items: string[]) => send<FilesResult>('my/cancel', { items })
export const removeFiles = (items: string[]) => send<FilesResult>('my/remove', { items })
export type MainChange = { mine?: boolean; common?: boolean }
/** Make a recording the main one of its book or take that back; what is not named stays as it is. */
export const setMain = (item: string, lists: MainChange) => send<{ main: [boolean, boolean] }>('my/main', { item, ...lists })
/** `common`: on which lists, false is the person's own, true the one for all listeners. Answers what this has hidden. */
export const hideBooks = (items: string[], kinds: HideKind[], common: boolean[]) =>
  send<{ mine: string[]; common: number }>('my/hide', { items, kinds, common })
export const setStop = (entry: StopEntry, on: boolean, common: boolean, lang: string) =>
  send<StopLists>('my/stop', { kind: entry.kind, id: entry.id, on, common, lang })

export interface UploadedBook {
  /** where the form has put it, from the folder of the library */
  folder: string
  title: string
  author?: string
  series?: string
}

/** Books of one's own were uploaded: the module adds them to the library. done: false - it is busy and does it later. */
export const addUploaded = (library: string, books: UploadedBook[]) =>
  send<{ done: boolean; items: { item: string; title: string }[] }>('my/uploaded', { library, books })

/** Books get hidden within a second or two; wait for it, so that the next page is already right. */
export async function waitForStops(): Promise<StopLists> {
  let lists = await getStops()
  for (let i = 0; lists.busy && i < 40; i++) {
    await new Promise((resolve) => setTimeout(resolve, 500))
    lists = await getStops()
  }
  return lists
}
