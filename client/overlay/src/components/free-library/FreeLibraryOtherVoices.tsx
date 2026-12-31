'use client'

import Tooltip from '@/components/ui/Tooltip'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import Link from 'next/link'
import { useFreeLibrary } from './activity'
import NarratorRating from './NarratorRating'
import PinButton from './PinButton'
import { usePlayVoice, useVoices, useVoiceText, type VoiceBook } from './voices'

/** After the "Narrators" row of a book: its other recordings. Play at once, open the page, or make the main one. */
export default function FreeLibraryOtherVoices({ itemId, ...book }: VoiceBook & { itemId: string }) {
  const t = useTypeSafeTranslations()
  const text = useVoiceText()
  const others = useVoices(itemId, true).filter((voice) => voice.item !== itemId)
  const pins = !!useFreeLibrary(book.libraryId)?.one_card
  const { play, starting, isPlaying } = usePlayVoice(book)
  if (!others.length) return null
  return (
    <div className="flex flex-col md:flex-row" cy-id="freeLibraryOtherVoices">
      <div className="text-foreground-subdued w-32 shrink-0 text-sm font-medium uppercase md:pt-1">{t('FreeLibraryOtherVoices')}</div>
      <ul className="max-w-xl min-w-0 flex-1 text-base">
        {others.map((voice) => {
          const { name, details } = text(voice)
          const label = t(isPlaying(voice) ? 'FreeLibraryPauseVoice' : 'FreeLibraryListenTo', { name })
          return (
            <li key={voice.item} className="flex items-center gap-1">
              {voice.text ? (
                <span
                  className="material-symbols text-foreground-muted -ms-2.5 flex h-11 w-11 items-center justify-center text-2xl md:-ms-1 md:h-8 md:w-8"
                  aria-hidden="true"
                >
                  menu_book
                </span>
              ) : voice.sound === 'away' ? (
                <Tooltip text={t('FreeLibraryOpenVoice', { name })} position="top" className="flex shrink-0">
                  <Link
                    href={`/library/${book.libraryId}/item/${voice.item}`}
                    aria-label={t('FreeLibraryOpenVoice', { name })}
                    className="text-foreground-muted hover:bg-primary-hover -ms-2.5 flex h-11 w-11 items-center justify-center rounded-md md:-ms-1 md:h-8 md:w-8"
                  >
                    <span className="material-symbols text-2xl" aria-hidden="true">
                      cloud_download
                    </span>
                  </Link>
                </Tooltip>
              ) : (
                <Tooltip text={label} position="top" className="flex shrink-0">
                  <button
                    type="button"
                    aria-label={label}
                    disabled={starting !== null}
                    onClick={() => play(voice)}
                    className="text-success hover:bg-primary-hover -ms-2.5 flex h-11 w-11 cursor-pointer items-center justify-center rounded-md disabled:cursor-wait md:-ms-1 md:h-8 md:w-8"
                  >
                    <span className="material-symbols fill text-2xl" aria-hidden="true">
                      {isPlaying(voice) ? 'pause' : 'play_arrow'}
                    </span>
                  </button>
                </Tooltip>
              )}
              <span className="min-w-0 flex-1 leading-tight">
                <Link href={`/library/${book.libraryId}/item/${voice.item}`} className="text-foreground link-underline">
                  {name}
                </Link>
                {details && <span className="text-foreground-muted text-sm"> ({details})</span>}
                {pins && !voice.main[0] && voice.main[1] && <span className="text-foreground-muted text-sm">, {t('FreeLibraryMainByAdmin')}</span>}
              </span>
              {voice.rated && !voice.text && <NarratorRating rating={voice.rating} />}
              {pins && <PinButton item={voice.item} libraryId={book.libraryId} main={voice.main} />}
            </li>
          )
        })}
      </ul>
    </div>
  )
}
