import { cookies } from 'next/headers'
import type { SeriesPlace } from './api'

const MODULE_URL = process.env.FREE_LIBRARY_URL || 'http://127.0.0.1:13379'

/**
 * Lists of the module's own library go through the module: a book with several recordings stands in them once,
 * and they may be sorted by ratings. null: another library, or the module does not answer; then ask Audiobookshelf itself.
 */
export const askFreeLibrary = <T>(path: string) => ask<T>('my/page', { path })

/** The page of a series that has others inside or is inside of one; null: it is a plain series. */
export const getSeriesPlace = (library: string, id: string) => ask<SeriesPlace>('my/series', { library, id })

async function ask<T>(command: string, body: object): Promise<T | null> {
  const token = (await cookies()).get('access_token')?.value
  if (!token) return null
  try {
    const response = await fetch(`${MODULE_URL}/${command}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify(body),
      cache: 'no-store',
      signal: AbortSignal.timeout(120_000)
    })
    const answer = response.ok ? await response.json() : null
    return answer?.ok ? (answer.data as T) : null
  } catch {
    return null
  }
}
