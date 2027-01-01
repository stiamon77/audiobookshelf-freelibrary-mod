import { getPlayableLibraryItemAction } from '@/app/actions/mediaActions'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import type { LibraryItem } from '@/types/api'
import { useLocale } from 'next-intl'
import { useCallback, useEffect, useRef, useSyncExternalStore } from 'react'
import { pollNow } from './activity'
import { download, getActivity, getItem } from './api'

const POLL_MS = 3000
const AWAY = ['stub', 'queued', 'loading']

/** The book somebody wants to listen to, while its files are on the way to the server. One for the page: the last one asked for. */
let waiting: string | null = null
let turn = 0
const listeners = new Set<() => void>()

function setWaiting(id: string | null) {
  waiting = id
  listeners.forEach((listener) => listener())
}

/** Will this book start by itself when its files come? */
export const useWaitsToPlay = (itemId: string) =>
  useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => {
        listeners.delete(listener)
      }
    },
    () => waiting === itemId,
    () => false
  )

interface Play {
  libraryItem: LibraryItem
  episodeId?: string | null
}

/**
 * Every play button of the web client comes through here. A book whose files are not on the server yet has only a stand-in:
 * instead of it the files are asked for, and the book starts when they are there.
 */
export function useHeldPlay<P extends Play>(play: (params: P) => Promise<void>) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const { showToast } = useGlobalToast()
  const latest = useRef(play)
  useEffect(() => {
    latest.current = play
  }, [play])

  return useCallback(
    async (params: P) => {
      const mine = ++turn
      const current = () => mine === turn
      const { id, libraryId } = params.libraryItem
      if (waiting) setWaiting(null)
      if (params.episodeId || params.libraryItem.mediaType !== 'book') return latest.current(params)

      const ours = (await getActivity().catch(() => null))?.library_id === libraryId
      const info = ours ? await getItem(id, locale).catch(() => null) : null
      if (!current()) return
      if (!info || !AWAY.includes(info.state) || (info.state === 'stub' && !info.can_download)) return latest.current(params)
      if (info.state === 'stub' && !(await download([id]).catch(() => null))) return current() ? latest.current(params) : undefined
      if (!current()) return
      setWaiting(id)
      pollNow()
      if (!window.location.pathname.endsWith(id)) showToast(t('FreeLibraryStartsToast'), { type: 'info' })

      const wait = async () => {
        while (current()) {
          await new Promise((resolve) => setTimeout(resolve, POLL_MS))
          const now = await getItem(id, locale).catch(() => undefined)
          if (!current()) return
          if (now === undefined || ['queued', 'loading'].includes(now?.state ?? '')) continue // no answer: the module may be restarting
          setWaiting(null)
          if (now?.state === 'audio') {
            const libraryItem = await getPlayableLibraryItemAction(id).catch(() => null)
            if (libraryItem && current()) await latest.current({ ...params, libraryItem })
          } else if (now?.error) {
            showToast(t(now.error === 'low_space' ? 'FreeLibraryItemNoRoom' : 'FreeLibraryDidNotCome'), { type: 'error' })
          }
          return
        }
      }
      void wait()
    },
    [locale, showToast, t]
  )
}
