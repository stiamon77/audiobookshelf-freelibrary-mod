'use client'

import Btn from '@/components/ui/Btn'
import Checkbox from '@/components/ui/Checkbox'
import type { ContextMenuDropdownItem } from '@/components/ui/ContextMenuDropdown'
import IconBtn from '@/components/ui/IconBtn'
import Tooltip from '@/components/ui/Tooltip'
import ConfirmDialog, { type ConfirmState } from '@/components/widgets/ConfirmDialog'
import { useClickOutside } from '@/hooks/useClickOutside'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import type { SelectedMediaItem } from '@/lib/selectedMediaItem'
import { autoUpdate, offset, shift, useFloating } from '@floating-ui/react-dom'
import Link from 'next/link'
import { type RefObject, useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useCancelable, useDownloading, useFreeLibrary } from './activity'
import type { HideKind } from './api'
import { useCards } from './cards'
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

  const away = cards.filter(({ id, card }) => !card.audio && !downloading.includes(id))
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
    hide: (kinds: HideKind[], common?: boolean[]) =>
      run(
        hide(
          cards.map(({ id }) => id),
          kinds,
          common
        )
      )
  }

  /** On a phone the bar has no room for more icons, so there the commands are in its menu. */
  const menuItems: ContextMenuDropdownItem[] = []
  if (library && cards.length) {
    if (library.stops) {
      menuItems.push({
        text: t('FreeLibraryAddToStopList'),
        action: '',
        subitems: (['author', 'book'] as const).map((kind) => ({
          text: t(kind === 'book' ? 'FreeLibraryBook' : 'FreeLibraryAuthor', { count: cards.length }),
          action: `free-library-hide-${kind}`
        }))
      })
    }
    if (library.can_download && away.length)
      menuItems.push({ text: t('FreeLibraryLoadMany', { count: away.length, size: sum(away) }), action: 'free-library-load' })
    if (cancelable) menuItems.push({ text: t('FreeLibraryCancel'), action: 'free-library-cancel' })
    if (library.can_remove && here.length)
      menuItems.push({ text: t('FreeLibraryRemoveMany', { count: here.length, size: sum(here) }), action: 'free-library-remove' })
  }
  /** true: it was a command of the module */
  const handleMenu = (action: string) => {
    if (action === 'free-library-load') void handlers.load()
    else if (action === 'free-library-cancel') void handlers.cancel()
    else if (action === 'free-library-remove') handlers.remove()
    else if (action === 'free-library-hide-book') void handlers.hide(['book'])
    else if (action === 'free-library-hide-author') void handlers.hide(['author'])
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
    menuItems: menuItems.map((item) => ({ ...item, own: true })),
    handleMenu,
    ...handlers
  }
}

type Batch = ReturnType<typeof useFreeLibraryBatch>

function StopListForm({
  count,
  busy,
  own,
  forAll,
  anchor,
  onHide,
  onClose
}: {
  count: number
  busy: boolean
  /** which of the two lists this person may use */
  own: boolean
  forAll: boolean
  anchor: RefObject<HTMLButtonElement | null>
  onHide: Batch['hide']
  onClose: () => void
}) {
  const t = useTypeSafeTranslations()
  const [author, setAuthor] = useState(false)
  const [book, setBook] = useState(false)
  const [mine, setMine] = useState(own)
  const [common, setCommon] = useState(!own)
  const lists = [...(mine ? [false] : []), ...(common ? [true] : [])]
  const ref = useRef<HTMLFormElement>(null)
  const { refs, floatingStyles } = useFloating({
    placement: 'bottom',
    strategy: 'fixed',
    elements: { reference: anchor.current },
    middleware: [offset(8), shift({ padding: 8 })],
    whileElementsMounted: autoUpdate
  })
  useClickOutside(ref, anchor, onClose, true)
  useEffect(() => {
    const button = anchor.current
    ref.current?.querySelector('input')?.focus()
    return () => button?.focus()
  }, [anchor])

  return createPortal(
    <form
      ref={(node) => {
        ref.current = node
        refs.setFloating(node)
      }}
      style={floatingStyles}
      role="dialog"
      aria-label={t('FreeLibraryAddToStopList')}
      onKeyDown={(event) => {
        if (event.key !== 'Escape') return
        event.stopPropagation()
        onClose()
      }}
      onSubmit={(event) => {
        event.preventDefault()
        const kinds: HideKind[] = [...(author ? (['author'] as const) : []), ...(book ? (['book'] as const) : [])]
        if (kinds.length && lists.length) void onHide(kinds, lists).then((done) => done && onClose())
      }}
      className="bg-primary border-border z-80 flex w-72 flex-col gap-3 rounded-md border p-4 shadow-lg"
    >
      <p className="font-semibold">{t('FreeLibraryAddToStopList')}</p>
      <Checkbox label={t('FreeLibraryAuthor', { count })} value={author} onChange={setAuthor} />
      <Checkbox label={t('FreeLibraryBook', { count })} value={book} onChange={setBook} />
      {own && forAll && (
        <fieldset className="border-border flex flex-col gap-3 border-t pt-3">
          <legend className="sr-only">{t('FreeLibraryHideFrom')}</legend>
          <Checkbox label={t('FreeLibraryFromMe')} value={mine} onChange={setMine} />
          <Checkbox label={t('FreeLibraryFromAll')} value={common} onChange={setCommon} />
        </fieldset>
      )}
      <p className="text-foreground-muted text-sm">
        {t(common ? 'FreeLibraryStopHelpAll' : 'FreeLibraryStopHelp')}{' '}
        <Link href="/account/free-library" className="text-foreground underline">
          {t('FreeLibraryStopsOpen')}
        </Link>
      </p>
      <Btn
        type="submit"
        size="small"
        color="bg-success text-success-foreground"
        disabled={busy || (!author && !book) || !lists.length}
        loading={busy}
        className="min-h-9 self-end"
      >
        {t('FreeLibraryAdd')}
      </Btn>
    </form>,
    document.body
  )
}

export function FreeLibraryBatchButtons({ batch, disabled }: { batch: Batch; disabled: boolean }) {
  const t = useTypeSafeTranslations()
  const [asking, setAsking] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const { library, busy } = batch
  if (!library) return null
  const off = disabled || busy
  return (
    <>
      {(library.stops || library.stops_common) && (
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
      {asking && (
        <StopListForm
          count={batch.count}
          busy={busy}
          own={library.stops}
          forAll={library.stops_common}
          anchor={button}
          onHide={batch.hide}
          onClose={() => setAsking(false)}
        />
      )}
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
