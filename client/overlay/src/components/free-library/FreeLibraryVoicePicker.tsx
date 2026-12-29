'use client'

import { getPlayableLibraryItemAction } from '@/app/actions/mediaActions'
import { useMediaContext } from '@/contexts/MediaContext'
import { useGlobalToast } from '@/contexts/ToastContext'
import { usePrimaryInputCanHover } from '@/hooks/useMediaQuery'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { autoUpdate, flip, offset, shift, useFloating } from '@floating-ui/react-dom'
import { type RefObject, useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { useVoices, useVoiceText } from './voices'

const OPEN_MS = 250
const CLOSE_MS = 200

interface FreeLibraryVoicePickerProps {
  itemId: string
  libraryId: string
  title: string
  author: string
  coverPath?: string | null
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

  useEffect(() => {
    const timer = setTimeout(() => setOpen(wanted), wanted ? OPEN_MS : CLOSE_MS)
    return () => clearTimeout(timer)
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

function VoiceList({ itemId, libraryId, title, author, coverPath, anchor, onOver, onClose }: VoiceListProps) {
  const t = useTypeSafeTranslations()
  const { showToast } = useGlobalToast()
  const { playItem, beginPlayRequest, isPlaying } = useMediaContext()
  const text = useVoiceText()
  const voices = useVoices(itemId, true)
  const [busy, setBusy] = useState(false)
  const { refs, floatingStyles } = useFloating({
    placement: 'bottom-start',
    strategy: 'fixed',
    elements: { reference: anchor.current },
    middleware: [offset(4), flip({ padding: 8 }), shift({ padding: 8 })],
    whileElementsMounted: autoUpdate
  })

  useEffect(() => () => onOver(false), [onOver])
  if (voices.length < 2) return null

  const play = async (voice: (typeof voices)[number]) => {
    const isCurrentRequest = beginPlayRequest()
    setBusy(true)
    try {
      const libraryItem = await getPlayableLibraryItemAction(voice.item)
      if (!isCurrentRequest()) return
      await playItem({
        libraryItem,
        episodeId: null,
        queueItems: [
          {
            libraryItemId: voice.item,
            libraryId,
            episodeId: null,
            title,
            subtitle: author,
            caption: '',
            duration: voice.seconds ?? null,
            coverPath: coverPath ?? null
          }
        ]
      })
      onClose()
    } catch {
      showToast(t('FreeLibraryError_internal'), { type: 'error' })
    } finally {
      setBusy(false)
    }
  }

  return createPortal(
    <div
      ref={refs.setFloating}
      style={floatingStyles}
      role="group"
      aria-label={t('FreeLibraryChooseVoice')}
      onMouseEnter={() => onOver(true)}
      onMouseLeave={() => onOver(false)}
      className="bg-primary border-border z-50 w-72 max-w-[calc(100vw-1rem)] rounded-md border py-1 shadow-lg"
    >
      <p className="text-foreground-muted px-3 py-1 text-sm">{t('FreeLibraryChooseVoice')}</p>
      <ul className="max-h-64 overflow-y-auto">
        {voices.map((voice) => {
          const { name, details } = text(voice)
          return (
            <li key={voice.item}>
              <button
                type="button"
                disabled={busy}
                onClick={() => play(voice)}
                className="hover:bg-primary-hover flex w-full cursor-pointer items-center gap-2 px-3 py-1.5 text-start disabled:cursor-wait"
              >
                <span className="material-symbols fill text-success text-2xl" aria-hidden="true">
                  {isPlaying(voice.item, null) ? 'graphic_eq' : 'play_arrow'}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate">{name}</span>
                  {details && <span className="text-foreground-muted block text-sm">{details}</span>}
                </span>
              </button>
            </li>
          )
        })}
      </ul>
    </div>,
    document.body
  )
}
