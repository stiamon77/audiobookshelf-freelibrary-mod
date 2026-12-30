'use client'

import Tooltip from '@/components/ui/Tooltip'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import { useDownloadState, useFreeLibrary } from './activity'
import { useCard } from './cards'

const PILL = 'flex h-[1.5em] items-center justify-center rounded-full bg-black/70 shadow-sm'

/** On a cover: are the files on the server, or how much of them is already downloaded, and how many recordings the book has. */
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
  if (!card || (card.audio === null && card.voices < 2)) return null
  const text = t(card.audio ? 'FreeLibraryCardAudio' : 'FreeLibraryCardStub')
  const voices = t('FreeLibraryVoicesCount', { count: card.voices })
  return (
    <div className="absolute inset-s-[0.375em] bottom-[0.375em] z-20 flex gap-[0.3em]">
      {card.audio !== null && (
        <Tooltip text={text} position="right" lazy>
          <span cy-id="freeLibraryState" role="img" aria-label={text} className={mergeClasses(PILL, 'w-[1.5em]')}>
            <span
              aria-hidden="true"
              className={mergeClasses('material-symbols', card.audio ? 'fill text-green-500' : 'text-gray-200')}
              style={{ fontSize: '1em' }}
            >
              {card.audio ? 'cloud_done' : 'cloud_off'}
            </span>
          </span>
        </Tooltip>
      )}
      {card.voices > 1 && (
        <Tooltip text={voices} position="right" lazy>
          <span cy-id="freeLibraryVoices" role="img" aria-label={voices} className={mergeClasses(PILL, 'gap-[0.15em] px-[0.4em] text-gray-200')}>
            <span aria-hidden="true" className="material-symbols fill" style={{ fontSize: '0.95em' }}>
              mic
            </span>
            <span aria-hidden="true" className="leading-none" style={{ fontSize: '0.85em' }}>
              {card.voices}
            </span>
          </span>
        </Tooltip>
      )}
    </div>
  )
}
