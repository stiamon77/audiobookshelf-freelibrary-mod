import { withBasePath } from '@/lib/basePath'

export interface FreeLibraryJob {
  kind: string
  stage?: string
  done?: number
  total?: number
  finished?: number
  /** it was interrupted and goes on by itself at this time, seconds since 1970 */
  again?: number
  /** what interrupted it, a code like error */
  why?: string
  error?: string
  params?: Record<string, string | number>
}

/** A catalog on its way to the server. It may take hours, the rest of the module works meanwhile. */
export interface BaseLoad {
  /** wait: the source is silent, it will be asked again at `at` */
  state: 'run' | 'wait' | 'paused' | 'failed'
  stage: 'find' | 'get' | 'recheck' | 'check' | 'index' | 'unzip' | 'open' | 'take' | 'copy' | 'upload'
  done: number
  total: number
  /** bytes a second */
  speed: number
  /** seconds */
  eta: number | null
  seconds: number
  peers: number | null
  parts: [number, number] | null
  /** bytes of this version that were here before */
  reused: number
  error: string | null
  params?: Record<string, string | number>
  at: number | null
  /** where it comes from: the link, or the path on the server ('up': sent from a page) */
  url: string
  kind: 'url' | 'file'
}

/** One line of the monitor. What is given depends on the state. */
export interface FreeLibraryTransfer {
  id: number
  /** the text of the book, not its sound */
  kind?: 'text'
  /** waits for another book from the same torrent */
  same?: boolean
  /** the book in Audiobookshelf, while its files are not here */
  item?: string | null
  title: string
  /** narrators: the same book may be there several times */
  who: string
  state: 'loading' | 'queued' | 'failed' | 'shared' | 'checking' | 'preparing' | 'error'
  done?: number
  total?: number
  speed?: number
  eta?: number | null
  source?: string | null
  size?: number
  error?: string
  /** when it is tried again by itself, seconds since 1970; null: it is not */
  again?: number | null
  up?: number
  peers?: number
}

export interface P2PSettings {
  port: number
  up_mb: number
  down_mb: number
  dht: boolean
  interface: string
  proxy_host: string
  proxy_port: number
  proxy_user: string
  /** how many books are downloaded together */
  at_once: number
}

export interface FreeLibraryTransfers {
  /** all the downloads wait, sharing goes on */
  paused: boolean
  settings: P2PSettings
  has_password: boolean
  interfaces: string[]
  vpn: string[]
  error: string | null
  total: { up?: number; peers: number; encrypted: number; incoming?: boolean; torrents?: number; listen_error?: string | null; port?: number; tracker?: number }
  uploaded: number
  /** bytes a second, of all downloads */
  down: number
  loading: FreeLibraryTransfer[]
  queued: FreeLibraryTransfer[]
  queued_count: number
  queued_size: number
  failed: FreeLibraryTransfer[]
  shared: FreeLibraryTransfer[]
  shared_count: number
}

export interface FreeLibraryState {
  has_key: boolean
  key_user: string | null
  source: { kind: 'url' | 'file'; url: string; file: string | null; auto_new: boolean; every: number; checked: number | null; error: string | null }
  catalog: { name: string | null; version: string; voices: number; texts: number; covers?: number } | null
  pending: { version: string; fresh: number; take: number; changed: number; gone: number; doubt?: boolean } | null
  path: string
  library: { name: string; icon: string; square: boolean; hide_single: boolean; later_only: boolean; percent: number }
  library_id: string | null
  library_missing: boolean
  download: { all: boolean; fresh: boolean; listen: boolean; space: boolean; min_free_gb: number; texts: boolean; night: boolean; night_hour: number }
  /** the time on the server: "12:30" */
  clock: string
  /** a book with several recordings stands on the shelves once */
  one_card: boolean
  /** a series that is part of another one stands inside it */
  nested_series: boolean
  extras: { ratings: boolean; community: boolean; own: boolean; stops: boolean; stops_own: boolean; stops_common: boolean; recs: boolean }
  done: number[]
  counts: { n: number; audio: number; failed: number; evicted: number; gone: number; waiting: number }
  /** books with a text, and how many of the texts are on the server */
  texts: { total: number; here: number; failed: number }
  loading: number
  supported: boolean
  disk: { free: number; total: number } | null
  low_space: { need: number; free: number; reserve: number } | null
  job: FreeLibraryJob | null
  /** the catalog that is being loaded */
  base: BaseLoad | null
  /** how the last one came */
  last_base: { seconds: number; got: number; reused: number; at: number } | null
  module: {
    version: string
    auto: boolean
    asked: boolean
    latest?: string
    checked?: number
    state?: string
    error?: string
    available?: boolean
    notes?: { en?: string; ru?: string }
  }
}

/** [book id, title, author ids, [genre, subgenre][], { language: [recordings, megabytes] }] */
export type CatalogBook = [number, string, number[], [number, number][], Record<string, [number, number]>]

export interface Choice {
  genres: number[]
  subs: number[]
  langs: string[]
  authors_off: number[]
  books_off: number[]
}

export interface FreeLibraryCatalog {
  books: CatalogBook[]
  genres: Record<string, string>
  authors: Record<string, string>
  langs: Record<string, string>
  sel: Choice
}

export interface ChoicePreview {
  total: number
  add: number
  remove: number
  remove_audio: number
}

export class FreeLibraryError extends Error {
  constructor(
    public code: string,
    public params: Record<string, string | number> = {}
  ) {
    super(code)
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let answer: { ok: boolean; data: T; error: string; params?: Record<string, string | number> }
  try {
    const response = await fetch(withBasePath(`/internal-api/free-library/${path}`), { cache: 'no-store', ...init })
    answer = await response.json()
  } catch {
    throw new FreeLibraryError('module_down')
  }
  if (!answer.ok) throw new FreeLibraryError(answer.error, answer.params)
  return answer.data
}

export const getState = () => request<FreeLibraryState>('state')
export const getTransfers = () => request<FreeLibraryTransfers>('transfers')
export const getCatalog = (lang: string) => request<FreeLibraryCatalog>(`choice?lang=${encodeURIComponent(lang)}`)
export const send = <T = FreeLibraryState>(command: string, body: object = {}) =>
  request<T>(command, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

const PIECE = 8 << 20
const TRIES = 8

/**
 * Sends files in pieces: no server or proxy on the way has to take gigabytes in one request, and after a break it goes on
 * from where it was, even if the page was opened again. `tell` gets how many bytes of all are there.
 */
export async function upload(files: File[], tell: (done: number) => void, signal: AbortSignal): Promise<FreeLibraryState> {
  let before = 0
  let failed = 0
  for (const file of files) {
    // without a piece it only says how much of the file is there
    const put = (at: number, piece = new Blob([])) =>
      request<{ at: number }>(
        `upload?${new URLSearchParams({ name: file.name, size: String(file.size), mark: `${file.size} ${file.lastModified}`, at: String(at) })}`,
        { method: 'POST', body: piece, signal }
      )
    for (let at = -1; at < file.size;) {
      if (at >= 0) tell(before + at)
      try {
        at = (await (at < 0 ? put(-1) : put(at, file.slice(at, at + PIECE)))).at
        failed = 0
      } catch (error) {
        const passing = error instanceof FreeLibraryError && ['module_down', 'internal'].includes(error.code)
        if (signal.aborted || !passing || ++failed > TRIES) throw error
        await new Promise((resolve) => setTimeout(resolve, 1000 * failed))
        at = -1
      }
    }
    before += file.size
  }
  tell(before)
  return send('uploaded', { files: files.map(({ name }) => name) })
}

/** What an add-on of the module wants to show, see server/addons.py */
export interface AddonButton {
  do: string
  label: string
  icon?: string
  main?: boolean
  danger?: boolean
  /** a question to ask first */
  ask?: string
  disabled?: boolean
}
export interface AddonField {
  key: string
  label: string
  /** folder: a path, with a button to look through the folders of the server */
  type: 'text' | 'number' | 'password' | 'switch' | 'folder'
  value: string | number | boolean
  help?: string
  placeholder?: string
  /** takes the whole line */
  wide?: boolean
}
export interface AddonRow {
  id: string
  title: string
  text?: string
  icon?: string
  tone?: 'ok' | 'warn' | 'error'
  buttons?: AddonButton[]
  /** a button that puts this on the clipboard */
  copy?: { label: string; text: string }
  /** numbers with their names, in a line under the text */
  facts?: { label: string; text: string; tone?: 'ok' }[]
  /** what the row is sorted by, by the keys of the list */
  sort?: Record<string, string | number | null>
}
export type AddonBlock =
  | { kind: 'note'; tone: 'ok' | 'warn' | 'error' | 'info'; text: string }
  | { kind: 'text'; text: string }
  | { kind: 'progress'; text: string; done: number; total: number }
  | { kind: 'form'; id: string; fields: AddonField[]; buttons: AddonButton[] }
  | { kind: 'buttons'; buttons: AddonButton[] }
  | { kind: 'list'; id: string; title?: string; rows: AddonRow[]; empty?: string; sort?: { key: string; label: string; down?: boolean }[] }
export interface AddonSection {
  id: string
  title: string
  icon: string
  summary: string
  blocks: AddonBlock[]
}
export interface AddonView {
  id: string
  title: string
  icon: string
  error?: string
  sections?: AddonSection[]
}
export const getAddons = () => request<AddonView[]>('addons')
export const sendAddon = (addon: string, command: string, data: object = {}) => send<AddonView[]>('addon', { addon, do: command, data })
