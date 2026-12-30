'use client'

import type { ContextMenuDropdownItem } from '@/components/ui/ContextMenuDropdown'
import IconBtn from '@/components/ui/IconBtn'
import Tooltip from '@/components/ui/Tooltip'
import ConfirmDialog, { type ConfirmState } from '@/components/widgets/ConfirmDialog'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import type { SelectedMediaItem } from '@/lib/selectedMediaItem'
import { useMemo, useRef, useState } from 'react'
import { useCancelable, useDownloading, useFreeLibrary } from './activity'
import { useCards } from './cards'
import { type StopPick, StopPopover, unpackStops, useStopChoices } from './FreeLibraryStopForm'
import { useBookCommands, useSize } from './useBookCommands'

const NOTHING: string[] = []

/** The module's part of the bar that appears when books are selected. */
export function useFreeLibraryBatch(selectedItems: readonly SelectedMediaItem[], libraryId?: string, clearSelection?: () => void) {
  const t = useTypeSafeTranslations()
  const size = useSize()
  const library = useFreeLibrary(libraryId)
  const ids = useMemo(() => (library ? selectedItems.filter((item) => !item.episodeId).map((item) => item.libraryItemId) : NOTHING), [library, selectedItems])
  const cards = useCards(ids)
  const downloading = useDownloading(ids)
  const cancelable = useCancelable(ids)
  const { load, cancel, remove, hide, question } = useBookCommands(libraryId)
  const [busy, setBusy] = useState(false)
  const [confirmState, setConfirmState] = useState<ConfirmState | null>(null)

  const away = cards.filter(({ id, card }) => card.audio === false && !downloading.includes(id))
  const here = cards.filter(({ card }) => card.audio)
  const sum = (part: typeof cards) => size(part.reduce((all, { card }) => all + card.size, 0))

  const run = async (command: Promise<boolean>) => {
    setBusy(true)
    const done = await command
    setBusy(false)
    if (done) clearSelection?.()
    return done
  }
  const handlers = {
    load: () => run(load(away.map(({ id }) => id))),
    remove: () =>
      setConfirmState({
        ...question(
          here.length,
          here.reduce((all, { card }) => all + card.size, 0)
        ),
        onConfirm: () => {
          setConfirmState(null)
          void run(remove(here.map(({ id }) => id)))
        }
      }),
    cancel: () => run(cancel(cancelable.split(','))),
    hide: (pick: StopPick) =>
      run(
        hide(
          cards.map(({ id }) => id),
          pick
        )
      )
  }

  const stopChoices = useStopChoices()
  // of the genres only those all the selected books have: a tick must not hide more than it seems to
  const genres = cards.length ? cards[0].card.genres.filter(([id]) => cards.every(({ card }) => card.genres.some(([other]) => other === id))) : []
  const narrator = cards.some(({ card }) => card.narrators.length) ? undefined : null
  const choices = library ? stopChoices({ own: library.stops, forAll: library.stops_common, count: cards.length, narrator, genres }) : []

  /** On a phone the bar has no room for more icons, so there the commands are in its menu. */
  const menuItems: ContextMenuDropdownItem[] = []
  if (library && cards.length) {
    if (choices.length) {
      menuItems.push({ text: t('FreeLibraryAddToStopList'), action: '', subitems: choices.map((choice) => ({ ...choice, action: 'free-library-hide' })) })
    }
    if (library.can_download && away.length)
      menuItems.push({ text: t('FreeLibraryLoadMany', { count: away.length, size: sum(away) }), action: 'free-library-load' })
    if (cancelable) menuItems.push({ text: t('FreeLibraryCancel'), action: 'free-library-cancel' })
    if (library.can_remove && here.length)
      menuItems.push({ text: t('FreeLibraryRemoveMany', { count: here.length, size: sum(here) }), action: 'free-library-remove' })
  }
  /** true: it was a command of the module */
  const handleMenu = (action: string, data?: Record<string, string>) => {
    if (action === 'free-library-load') void handlers.load()
    else if (action === 'free-library-cancel') void handlers.cancel()
    else if (action === 'free-library-remove') handlers.remove()
    else if (action === 'free-library-hide') void handlers.hide(unpackStops(data))
    else return false
    return true
  }

  return {
    library: cards.length ? library : null,
    count: cards.length,
    loadText: away.length ? t('FreeLibraryLoadMany', { count: away.length, size: sum(away) }) : t('FreeLibraryAllLoaded'),
    removeText: here.length ? t('FreeLibraryRemoveMany', { count: here.length, size: sum(here) }) : t('FreeLibraryNothingLoaded'),
    canLoad: away.length > 0,
    canRemove: here.length > 0,
    canCancel: !!cancelable,
    busy,
    confirmState,
    closeConfirm: () => setConfirmState(null),
    choices,
    menuItems: menuItems.map((item) => ({ ...item, own: true })),
    handleMenu,
    ...handlers
  }
}

type Batch = ReturnType<typeof useFreeLibraryBatch>

export function FreeLibraryBatchButtons({ batch, disabled }: { batch: Batch; disabled: boolean }) {
  const t = useTypeSafeTranslations()
  const [asking, setAsking] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const { library, busy } = batch
  if (!library) return null
  const off = disabled || busy
  return (
    <>
      {batch.choices.length > 0 && (
        <Tooltip text={t('FreeLibraryAddToStopList')} position="bottom" className="hidden md:inline-flex">
          <IconBtn
            ref={button}
            size="small"
            ariaLabel={t('FreeLibraryAddToStopList')}
            aria-haspopup="dialog"
            aria-expanded={asking}
            disabled={off}
            onClick={() => setAsking(!asking)}
          >
            visibility_off
          </IconBtn>
        </Tooltip>
      )}
      {asking && <StopPopover choices={batch.choices} busy={busy} anchor={button} onApply={batch.hide} onClose={() => setAsking(false)} />}
      {library.can_download && (
        <Tooltip text={batch.loadText} position="bottom" className="hidden md:inline-flex">
          <IconBtn size="small" ariaLabel={batch.loadText} disabled={off || !batch.canLoad} onClick={() => void batch.load()}>
            cloud_download
          </IconBtn>
        </Tooltip>
      )}
      {batch.canCancel && (
        <Tooltip text={t('FreeLibraryCancel')} position="bottom" className="hidden md:inline-flex">
          <IconBtn size="small" ariaLabel={t('FreeLibraryCancel')} disabled={off} onClick={() => void batch.cancel()}>
            cancel
          </IconBtn>
        </Tooltip>
      )}
      {library.can_remove && (
        <Tooltip text={batch.removeText} position="bottom" className="hidden md:inline-flex">
          <IconBtn size="small" ariaLabel={batch.removeText} disabled={off || !batch.canRemove} onClick={batch.remove}>
            folder_delete
          </IconBtn>
        </Tooltip>
      )}
      {batch.confirmState && <ConfirmDialog {...batch.confirmState} title={t('FreeLibraryRemoveTitle')} onClose={batch.closeConfirm} />}
    </>
  )
}
