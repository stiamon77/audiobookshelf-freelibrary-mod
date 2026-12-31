'use client'

import { usePrimaryInputCanHover } from '@/hooks/useMediaQuery'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import { autoUpdate, flip, offset, shift, useFloating } from '@floating-ui/react-dom'
import { useRouter } from 'next/navigation'
import { type RefObject, useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { useFreeLibrary } from './activity'
import NarratorRating from './NarratorRating'
import PinButton from './PinButton'
import { usePlayVoice, useVoices, useVoiceText, type VoiceBook } from './voices'

const OPEN_MS = 250
const CLOSE_MS = 200
const AFTER_SCROLL_MS = 700

interface FreeLibraryVoicePickerProps extends VoiceBook {
  itemId: string
  anchor: RefObject<HTMLElement | null>
  /** The pointer is over the card and nothing else is going on there. */
  hovering: boolean
}

/** Point at a card, and if the book has several recordings, choose whose voice to listen to. */
export default function FreeLibraryVoicePicker(props: FreeLibraryVoicePickerProps) {
  const canHover = usePrimaryInputCanHover()
  const [overList, setOverList] = useState(false)
  const [open, setOpen] = useState(false)
  const wanted = canHover && (props.hovering || overList)

  const [scrolls, setScrolls] = useState(0)

  useEffect(() => {
    const timer = setTimeout(() => setOpen(wanted), !wanted ? CLOSE_MS : scrolls ? AFTER_SCROLL_MS : OPEN_MS)
    return () => clearTimeout(timer)
  }, [wanted, scrolls])

  // whoever scrolls the shelf must not get stuck on the list that appears under the pointer
  useEffect(() => {
    if (!wanted) {
      setScrolls(0)
      return
    }
    const handleWheel = (event: WheelEvent) => {
      const list = (event.target as Element).closest('[data-voice-list]')
      if (list && list.scrollHeight > list.clientHeight) return
      setOverList(false)
      setOpen(false)
      setScrolls((n) => n + 1)
    }
    window.addEventListener('wheel', handleWheel, { passive: true })
    return () => window.removeEventListener('wheel', handleWheel)
  }, [wanted])

  const close = () => {
    setOverList(false)
    setOpen(false)
  }
  return open ? <VoiceList {...props} onOver={setOverList} onClose={close} /> : null
}

interface VoiceListProps extends FreeLibraryVoicePickerProps {
  onOver: (over: boolean) => void
  onClose: () => void
}

function VoiceList({ itemId, anchor, onOver, onClose, ...book }: VoiceListProps) {
  const router = useRouter()
  const t = useTypeSafeTranslations()
  const text = useVoiceText()
  const voices = useVoices(itemId, true).filter((voice) => !voice.text)
  const pins = !!useFreeLibrary(book.libraryId)?.one_card
  const { play, starting, isPlaying } = usePlayVoice(book)
  // right under the cover, over the title: the cover is the first part of the card
  const { refs, floatingStyles } = useFloating({
    placement: 'bottom-start',
    strategy: 'fixed',
    elements: { reference: anchor.current?.firstElementChild ?? anchor.current },
    middleware: [offset(2), flip({ padding: 8 }), shift({ padding: 8 })],
    whileElementsMounted: autoUpdate
  })

  useEffect(() => () => onOver(false), [onOver])
  if (voices.length < 2) return null

  return createPortal(
    <div
      ref={refs.setFloating}
      style={floatingStyles}
      role="group"
      aria-label={t('FreeLibraryChooseVoice')}
      onMouseEnter={() => onOver(true)}
      onMouseLeave={() => onOver(false)}
      className="bg-primary/75 border-border z-50 w-88 max-w-[calc(100vw-1rem)] rounded-md border py-1 shadow-lg backdrop-blur-md"
    >
      <p className="px-3 py-1 text-sm font-semibold">{t('FreeLibraryChooseVoice')}</p>
      <ul data-voice-list className="max-h-64 overflow-y-auto overscroll-contain">
        {voices.map((voice) => {
          const { name, details } = text(voice)
          return (
            <li key={voice.item} className="hover:bg-primary-hover flex items-center pe-1.5">
              <button
                type="button"
                disabled={starting !== null}
                onClick={() => (voice.sound === 'away' ? router.push(`/library/${book.libraryId}/item/${voice.item}`) : play(voice).then(onClose))}
                className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 py-1.5 ps-3 pe-1.5 text-start disabled:cursor-wait"
              >
                <span
                  className={mergeClasses('material-symbols text-2xl', voice.sound === 'away' ? 'text-foreground-muted' : 'fill text-success')}
                  aria-hidden="true"
                >
                  {voice.sound === 'away' ? 'cloud_download' : isPlaying(voice) ? 'pause' : 'play_arrow'}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate">{name}</span>
                  <span className="block truncate text-sm opacity-90">
                    {details}
                    {pins && voice.main[0] && <span className="text-yellow-400">{`${details && ', '}${t('FreeLibraryIsMain')}`}</span>}
                    {pins && !voice.main[0] && voice.main[1] && `${details && ', '}${t('FreeLibraryMainByAdmin')}`}
                  </span>
                </span>
                {voice.rated && <NarratorRating rating={voice.rating} />}
              </button>
              {pins && <PinButton item={voice.item} libraryId={book.libraryId} main={voice.main} />}
            </li>
          )
        })}
      </ul>
    </div>,
    document.body
  )
}
