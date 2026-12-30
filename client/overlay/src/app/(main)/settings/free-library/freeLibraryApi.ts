import { withBasePath } from '@/lib/basePath'

export interface FreeLibraryJob {
  kind: string
  stage?: string
  done?: number
  total?: number
  finished?: number
  error?: string
  params?: Record<string, string | number>
}

/** One line of the monitor. What is given depends on the state. */
export interface FreeLibraryTransfer {
  id: number
  /** the book in Audiobookshelf, while its files are not here */
  item?: string | null
  title: string
  /** narrators: the same book may be there several times */
  who: string
  state: 'loading' | 'wait' | 'queued' | 'failed' | 'shared' | 'checking' | 'preparing' | 'error'
  done?: number
  total?: number
  speed?: number
  eta?: number | null
  source?: string | null
  size?: number
  error?: string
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
  source: { kind: 'url' | 'file'; url: string; file: string | null; auto_new: boolean; checked: number | null; error: string | null }
  catalog: { name: string | null; version: string; voices: number } | null
  pending: { version: string; fresh: number; take: number; changed: number; gone: number } | null
  path: string
  library: { name: string; icon: string; square: boolean; hide_single: boolean; later_only: boolean; percent: number }
  library_id: string | null
  library_missing: boolean
  download: { all: boolean; fresh: boolean; listen: boolean; space: boolean; min_free_gb: number }
  /** a book with several recordings stands on the shelves once */
  one_card: boolean
  /** a series that is part of another one stands inside it */
  nested_series: boolean
  extras: { ratings: boolean; community: boolean; own: boolean; stops: boolean; stops_own: boolean; stops_common: boolean }
  done: number[]
  counts: { n: number; audio: number; failed: number; evicted: number; gone: number; waiting: number }
  loading: number
  supported: boolean
  disk: { free: number; total: number } | null
  low_space: { need: number; free: number; reserve: number } | null
  job: FreeLibraryJob | null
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
export const upload = (file: File) => request<FreeLibraryState>(`upload?name=${encodeURIComponent(file.name)}`, { method: 'POST', body: file })
