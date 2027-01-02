'use client'

import { useEreader } from '@/contexts/EreaderContext'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useUser } from '@/contexts/UserContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { formatDuration } from '@/lib/formatDuration'
import { mergeClasses } from '@/lib/merge-classes'
import type { BookLibraryItem, PodcastLibraryItem } from '@/types/api'
import { useLocale } from 'next-intl'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { getItem, textCommand } from './api'
import { useItemInfo } from './itemInfo'
import { useBookCommands, useSize } from './useBookCommands'
import { useWaitsToPlay } from './useHeldPlay'

/** On a phone the buttons stand right under the title, then the ratings and the details, as in the app. */
const PHONE = `@media (width < 48rem) {
  .free-library-page { gap: 1rem; }
  .free-library-page > div { display: contents; }
  .free-library-page > div > * { order: 5; }
  .free-library-page > div:first-child > :first-child { order: 1; width: 100%; max-width: 18rem; margin-inline: auto; }
  .free-library-page > div:last-child > :first-child { order: 2; }
  .free-library-page > div > :has(> [cy-id='freeLibraryMain']) { order: 3; padding-top: 0; }
  .free-library-page > div:first-child > :nth-child(2) { order: 4; }
}`

interface FreeLibraryMainButtonsProps {
  libraryItem: BookLibraryItem | PodcastLibraryItem
  canPlay: boolean
  isPlaying: boolean
  onPlay: () => void
  onRead: () => void
  /** the buttons of Audiobookshelf: they stay for books of other libraries */
  children: ReactNode
}

/** "Listen" and "Read" side by side, each with the place where the person has stopped. What is not on the server yet is downloaded by the same button. */
export default function FreeLibraryMainButtons({ libraryItem, canPlay, isPlaying, onPlay, onRead, children }: FreeLibraryMainButtonsProps) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const size = useSize()
  const { info, run } = useItemInfo(libraryItem.id)
  const starting = useWaitsToPlay(libraryItem.id)
  const { load, cancel } = useBookCommands(libraryItem.libraryId)
  const { openEreader } = useEreader()
  const { userMediaProgress } = useUser()
  const { showToast } = useGlobalToast()
  const [busy, setBusy] = useState(false)
  /** "Read" was pressed: the text opens as soon as it is on the server */
  const [opening, setOpening] = useState(false)
  const here = useRef(true)
  useEffect(() => {
    here.current = true
    return () => {
      here.current = false
    }
  }, [])

  const media = libraryItem.media
  if (!info || libraryItem.mediaType !== 'book' || libraryItem.isMissing || libraryItem.isInvalid || !('tracks' in media)) return children

  const act = async (command: () => Promise<unknown>) => {
    setBusy(true)
    try {
      await run(async (lang) => {
        await command()
        return getItem(libraryItem.id, lang)
      })
    } catch {
      showToast(t('FreeLibraryError_internal'), { type: 'error' })
      setOpening(false)
    } finally {
      setBusy(false)
    }
  }

  const listen = (): TileProps | null => {
    if (info.state === 'text' || !canPlay) return null
    const length = formatDuration(media.duration ?? 0, t)
    if (info.state === 'stub') {
      return {
        icon: 'cloud_download',
        title: t('FreeLibraryListenShort'),
        details: `${t(info.wish && info.wish_at ? 'FreeLibraryAtNight' : 'FreeLibraryToLoad')} · ${size(info.size)}`,
        disabled: busy || !info.can_download,
        onClick: async () => {
          await act(() => load([libraryItem.id]))
          if (here.current) onPlay() // it waits for the files, see useHeldPlay
        }
      }
    }
    if (info.state === 'queued' || info.state === 'loading') {
      const { done = 0, total = 0 } = info.current ?? {}
      const percent = total ? Math.min(99, Math.floor((100 * done) / total)) : 0
      return {
        icon: info.can_cancel ? 'close' : 'cloud_download',
        title: total ? t('FreeLibraryLoadingShort', { n: percent }) : t('FreeLibraryCardQueued'),
        details:
          starting && !info.paused
            ? t('FreeLibraryStartsItself')
            : total
              ? t('FreeLibraryLoadingOf', { done: size(done), total: size(total) })
              : info.paused
                ? t('FreeLibraryPaused')
                : info.place
                  ? t('FreeLibraryItemQueued', { n: info.place })
                  : length,
        label: info.can_cancel ? t('FreeLibraryCancelShort') : undefined,
        loading: percent,
        disabled: busy || !info.can_cancel,
        onClick: () => act(() => cancel([libraryItem.id]))
      }
    }
    const progress = userMediaProgress.getForLibraryItem(libraryItem.id)
    const part = progress?.isFinished ? 1 : (progress?.progress ?? 0)
    return {
      icon: isPlaying ? 'pause' : 'play_arrow',
      title: isPlaying ? t('ButtonPause') : t('FreeLibraryListenShort'),
      details:
        part >= 1
          ? t('FreeLibraryListened')
          : part > 0
            ? t('FreeLibraryLeft', { time: formatDuration(Math.max(0, (progress?.duration || media.duration || 0) - (progress?.currentTime ?? 0)), t) })
            : length,
      progress: part,
      onClick: onPlay
    }
  }

  const read = (): TileProps | null => {
    const { text } = info
    const bytes = text?.size ? size(text.size) : ''
    const length = text?.pages ? t('FreeLibraryPages', { n: text.pages }) : bytes
    const place = (id: string) => userMediaProgress.getForLibraryItem(id)
    const part = (id: string) => Math.min(1, place(id)?.ebookProgress ?? 0)
    const reading = (id: string) => {
      const done = part(id)
      if (done <= 0) return length || (media.ebookFile?.ebookFormat ?? '').toUpperCase()
      return done > 0.995 ? t('FreeLibraryReadDone') : t('FreeLibraryReadPart', { n: Math.max(1, Math.round(100 * done)) })
    }
    const base = { title: t('ButtonRead'), icon: 'menu_book', tone: 'read' as const }
    if (!text) return media.ebookFile ? { ...base, details: reading(libraryItem.id), progress: part(libraryItem.id), onClick: onRead } : null
    // every recording has the same text, but the place is kept with one card: go on there
    const begun = text.cards.filter(({ item }) => part(item) > 0).sort((a, b) => (place(b.item)?.lastUpdate ?? 0) - (place(a.item)?.lastUpdate ?? 0))[0]
    const card = begun ?? text.cards.find(({ item }) => item === libraryItem.id) ?? { item: libraryItem.id, state: text.state, format: null }
    const open = (format: string | null) => {
      openEreader({ libraryItemId: card.item, title: media.metadata.title ?? '', ebookFormat: format ?? 'epub', epubsAllowScriptedContent: false })
    }
    if (card.state === 'here') return { ...base, details: reading(card.item), progress: part(card.item), onClick: () => open(card.format) }
    if (card.state === 'away') {
      return {
        ...base,
        icon: 'cloud_download',
        details: [t('FreeLibraryToLoad'), bytes].filter(Boolean).join(' · '),
        progress: part(card.item),
        disabled: busy || !text.can_load,
        onClick: async () => {
          setOpening(true)
          await act(() => textCommand(card.item, 'load', locale))
          for (let i = 0; i < 600 && here.current; i++) {
            await new Promise((resolve) => setTimeout(resolve, 1000))
            const now = await getItem(libraryItem.id, locale).catch(() => undefined)
            if (now === undefined) continue
            const found = now?.text?.cards.find(({ item }) => item === card.item)
            await run(async () => now)
            if (found?.state === 'here' && here.current) open(found.format)
            if (found?.state !== 'queued' && found?.state !== 'loading') break
          }
          setOpening(false)
        }
      }
    }
    return {
      ...base,
      icon: 'close',
      title: card.state === 'queued' ? t('FreeLibraryCardQueued') : t('FreeLibraryLoadingShort', { n: text.percent }),
      details: info.paused ? t('FreeLibraryPaused') : opening ? t('FreeLibraryOpensItself') : '',
      label: t('FreeLibraryCancelShort'),
      loading: text.percent,
      disabled: busy,
      onClick: () => act(() => textCommand(card.item, 'cancel', locale))
    }
  }

  const tiles = [listen(), read()].filter((tile) => tile !== null)
  if (!tiles.length) return children
  return (
    <div cy-id="freeLibraryMain" className="basis-full">
      <style href="free-library-page" precedence="default">
        {PHONE}
      </style>
      <div className="mb-1 flex max-w-md gap-2">
        {tiles.map((tile) => (
          <Tile key={tile.tone ?? 'listen'} {...tile} />
        ))}
      </div>
      {info.text?.error && info.text.state === 'away' && (
        <p role="status" className="text-warning mb-1 text-sm">
          {t(info.text.error === 'low_space' ? 'FreeLibraryItemNoRoom' : 'FreeLibraryTextFailed')}
        </p>
      )}
    </div>
  )
}

interface TileProps {
  icon: string
  title: string
  details: string
  /** missing: the title says it */
  label?: string
  /** 0..1, how far the person is */
  progress?: number
  /** percent of a download */
  loading?: number
  tone?: 'read'
  disabled?: boolean
  onClick: () => void
}

function Tile({ icon, title, details, label, progress = 0, loading, tone, disabled, onClick }: TileProps) {
  return (
    <button
      type="button"
      cy-id={tone === 'read' ? 'freeLibraryRead' : 'freeLibraryListen'}
      aria-label={label && `${label}. ${title}`}
      disabled={disabled}
      onClick={onClick}
      className={mergeClasses(
        'relative flex min-h-14 min-w-0 flex-1 cursor-pointer items-center gap-2 overflow-hidden rounded-lg px-3 text-start text-white shadow-md transition-[filter] hover:brightness-110 disabled:cursor-default disabled:opacity-60 disabled:hover:brightness-100',
        tone === 'read' ? 'bg-[#1565c0]' : 'bg-[#2e7d32]'
      )}
    >
      {loading !== undefined && (
        <span aria-hidden="true" className="absolute inset-y-0 start-0 bg-white/20 transition-[width] duration-300" style={{ width: `${loading}%` }} />
      )}
      <span className="material-symbols fill relative shrink-0" style={{ fontSize: 26 }} aria-hidden="true">
        {icon}
      </span>
      <span className="relative min-w-0">
        <span className="block truncate leading-5 font-semibold">{title}</span>
        {details && <span className="block truncate text-xs tabular-nums">{details}</span>}
      </span>
      {progress > 0 && (
        <span aria-hidden="true" className="absolute start-0 bottom-0 h-1 bg-yellow-400" style={{ width: `${Math.max(3, Math.min(100, 100 * progress))}%` }} />
      )}
    </button>
  )
}
