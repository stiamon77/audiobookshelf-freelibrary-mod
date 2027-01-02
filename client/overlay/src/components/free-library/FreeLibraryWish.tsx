'use client'

import Btn from '@/components/ui/Btn'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import { useLocale } from 'next-intl'
import { useState } from 'react'
import { getItem, setWish } from './api'
import { useItemInfo } from './itemInfo'
import { useBookCommands, useSize } from './useBookCommands'
import { nightPlanned, useWished, useWishList } from './wishes'

/** On the page of a book: puts it on the list "Want to listen" and takes it off. */
export function FreeLibraryWishButton({ itemId }: { itemId: string }) {
  const t = useTypeSafeTranslations()
  const { showToast } = useGlobalToast()
  const { info, run } = useItemInfo(itemId)
  const [busy, setBusy] = useState(false)
  if (!info || info.wish === undefined || info.state === 'text') return null

  const wished = info.wish
  const change = async () => {
    setBusy(true)
    try {
      await run(async (lang) => {
        await setWish([itemId], !wished, lang)
        return getItem(itemId, lang)
      })
    } catch {
      showToast(t('FreeLibraryError_internal'), { type: 'error' })
    } finally {
      setBusy(false)
    }
  }
  return (
    <Btn
      size="small"
      disabled={busy}
      onClick={change}
      ariaLabel={wished ? `${t('FreeLibraryWished')}. ${t('FreeLibraryWishRemove')}` : undefined}
      className={mergeClasses('ms-0 me-0.5 h-11 items-center gap-2 px-3 md:h-9', wished && 'border-yellow-400! text-yellow-400!')}
    >
      <span className="material-symbols text-xl" aria-hidden="true">
        {wished ? 'playlist_add_check' : 'playlist_add'}
      </span>
      {t(wished ? 'FreeLibraryWished' : 'FreeLibraryWish')}
    </Btn>
  )
}

/** Under a book of the list: is it here, and if not, when does it come? */
export function FreeLibraryWishState({ itemId }: { itemId: string }) {
  const t = useTypeSafeTranslations()
  const size = useSize()
  const book = useWished(itemId)
  if (!book || book.state === 'text' || book.state === 'own') return null
  const [icon, tone, text] =
    book.state === 'audio'
      ? ['check_circle', 'text-success', t('FreeLibraryWishReady')]
      : book.state === 'loading'
        ? ['downloading', 'text-yellow-400', t('FreeLibraryLoadingShort', { n: book.percent ?? 0 })]
        : book.state === 'queued'
          ? ['schedule', 'text-yellow-400', t('FreeLibraryCardQueued')]
          : book.error
            ? ['error', 'text-warning', t(book.error === 'low_space' ? 'FreeLibraryWishNoRoom' : 'FreeLibraryWishFailed')]
            : nightPlanned()
              ? ['bedtime', 'text-yellow-400', `${t('FreeLibraryAtNight')} · ${size(book.size)}`]
              : ['cloud_download', 'text-foreground-muted', size(book.size)]
  return (
    <p cy-id="freeLibraryWishState" className={mergeClasses('flex min-w-0 items-center gap-1', tone)} style={{ fontSize: '0.8em' }}>
      <span className="material-symbols fill" style={{ fontSize: '1.3em', lineHeight: 1 }} aria-hidden="true">
        {icon}
      </span>
      <span className="truncate">{text}</span>
    </p>
  )
}

interface FreeLibraryWishPanelProps {
  playlistId: string
  libraryId: string
  items: readonly { libraryItemId: string }[]
}

/** On the page of the playlist: when its books are downloaded, how much that is, and "now". Nothing for other playlists. */
export function FreeLibraryWishPanel({ playlistId, libraryId, items }: FreeLibraryWishPanelProps) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const size = useSize()
  const { list, load } = useWishList(playlistId, libraryId, items.map(({ libraryItemId }) => libraryItemId).join())
  const { load: download } = useBookCommands(libraryId)
  const [busy, setBusy] = useState(false)
  if (!list || Object.values(list.items).every(({ state }) => state === 'text' || state === 'own')) return null // nothing here comes at night

  const waiting = Object.entries(list.items).filter(([, { state }]) => state === 'stub')
  const going = Object.values(list.items).filter(({ state }) => state === 'loading' || state === 'queued').length
  const now = async () => {
    setBusy(true)
    await download(waiting.map(([id]) => id))
    await load()
    setBusy(false)
  }
  const title = list.left
    ? list.next
      ? t('FreeLibraryWishPlan', { time: new Intl.DateTimeFormat(locale, { timeStyle: 'short' }).format(list.next * 1000) })
      : t('FreeLibraryWishNoNight')
    : t(going ? 'FreeLibraryWishGoing' : 'FreeLibraryWishAllHere')
  return (
    <div cy-id="freeLibraryWishPanel" role="status" className="flex flex-wrap items-center gap-x-6 gap-y-2 px-2 pt-1">
      <p className="text-sm">
        <span className="block font-semibold">{title}</span>
        {list.left > 0 && <span className="text-foreground-muted">{t('FreeLibraryWishCount', { count: list.left, size: size(list.size) })}</span>}
      </p>
      {list.left > 0 && list.can_download && (
        <Btn size="small" disabled={busy} onClick={now} className="h-11 px-4 md:h-9">
          {t('FreeLibraryWishNow')}
        </Btn>
      )}
    </div>
  )
}
