'use client'

import Tooltip from '@/components/ui/Tooltip'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import { useDownloadState, useFreeLibrary } from './activity'
import { useCard } from './cards'

const PILL = 'flex h-[1.5em] items-center justify-center rounded-full bg-black/70 shadow-sm'

/** On a cover: can the book be listened to and read, how many recordings it has, or how much is already downloaded. */
export default function FreeLibraryBadge({ itemId, libraryId }: { itemId: string; libraryId: string }) {
  const t = useTypeSafeTranslations()
  const ours = useFreeLibrary(libraryId) !== null
  const loading = useDownloadState(itemId)
  const card = useCard(ours ? itemId : null)

  if (loading !== null) {
    // the button with three dots stands in the same corner: it goes above the bar
    const percent = loading === 'queued' ? 0 : loading
    const text = loading === 'queued' ? t('FreeLibraryCardQueued') : t('FreeLibraryCardLoading', { n: percent })
    return (
      <div
        data-free-library-loading
        cy-id="freeLibraryLoading"
        className="absolute inset-x-0 bottom-0 z-10 bg-black/80 text-white"
        style={{ padding: '0.3em 0.5em 0.5em' }}
      >
        <style href="free-library-loading" precedence="default">
          {`[cy-id='MediaCard']:has([data-free-library-loading]) [cy-id='moreButton'] { bottom: 2.5em; }`}
        </style>
        <p className="truncate text-center" style={{ fontSize: '0.75em' }}>
          {text}
        </p>
        <div
          role="progressbar"
          aria-label={text}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent}
          className="mt-[0.25em] h-[0.25em] overflow-hidden rounded-full bg-white/30"
        >
          <div className="h-full rounded-full bg-green-500 transition-[width] duration-300" style={{ width: `${percent}%` }} />
        </div>
      </div>
    )
  }
  if (!card?.sound && !card?.text) return null
  return (
    <div className="absolute inset-s-[0.375em] bottom-[0.375em] z-20 flex gap-[0.3em]">
      {card.sound && <MediaMark kind="sound" here={card.sound === 'here'} count={card.voices} />}
      {card.text && <MediaMark kind="text" here={card.text === 'here'} />}
    </div>
  )
}

/** Headphones: the book can be listened to; a book: it can be read. Colored when it is on the server, white when it has to be downloaded. */
function MediaMark({ kind, here, count = 0 }: { kind: 'sound' | 'text'; here: boolean; count?: number }) {
  const t = useTypeSafeTranslations()
  const state = t(kind === 'text' ? (here ? 'FreeLibraryTextHere' : 'FreeLibraryTextAway') : here ? 'FreeLibrarySoundHere' : 'FreeLibrarySoundAway')
  const text = count > 1 ? `${state}. ${t('FreeLibraryVoicesCount', { count })}` : state
  return (
    <Tooltip text={text} position="right" lazy>
      <span
        cy-id={kind === 'text' ? 'freeLibraryText' : 'freeLibraryState'}
        role="img"
        aria-label={text}
        className={mergeClasses(PILL, 'min-w-[1.5em] gap-[0.15em]', count > 1 && 'px-[0.4em]')}
      >
        <span
          aria-hidden="true"
          className={mergeClasses('material-symbols', here ? (kind === 'text' ? 'fill text-[#7dbdff]' : 'fill text-[#4ade80]') : 'text-gray-200')}
          style={{ fontSize: '1em' }}
        >
          {kind === 'text' ? 'menu_book' : 'headphones'}
        </span>
        {count > 1 && (
          <span aria-hidden="true" className="leading-none text-white" style={{ fontSize: '0.85em' }}>
            {count}
          </span>
        )}
      </span>
    </Tooltip>
  )
}
