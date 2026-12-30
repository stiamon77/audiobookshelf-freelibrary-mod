import { cookies } from 'next/headers'

const MODULE_URL = process.env.FREE_LIBRARY_URL || 'http://127.0.0.1:13379'

/**
 * Lists of the module's own library go through the module: a book with several recordings stands in them once,
 * and they may be sorted by ratings. null: another library, or the module does not answer; then ask Audiobookshelf itself.
 */
export async function askFreeLibrary<T>(path: string): Promise<T | null> {
  const token = (await cookies()).get('access_token')?.value
  if (!token) return null
  try {
    const response = await fetch(`${MODULE_URL}/my/page`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ path }),
      cache: 'no-store',
      signal: AbortSignal.timeout(120_000)
    })
    const answer = response.ok ? await response.json() : null
    return answer?.ok ? (answer.data as T) : null
  } catch {
    return null
  }
}
