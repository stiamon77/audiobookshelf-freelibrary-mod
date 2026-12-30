'use client'

import Btn from '@/components/ui/Btn'
import IconBtn from '@/components/ui/IconBtn'
import Tooltip from '@/components/ui/Tooltip'
import ConfirmDialog, { type ConfirmState } from '@/components/widgets/ConfirmDialog'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import { useRouter } from 'next/navigation'
import { useRef, useState } from 'react'
import { useFreeLibrary } from './activity'
import { getItem, type ItemInfo, type StopKind } from './api'
import { type StopPick, StopPopover, useStopChoices } from './FreeLibraryStopForm'
import { useItemInfo } from './itemInfo'
import { useBookCommands, useSize } from './useBookCommands'

interface FreeLibraryItemButtonsProps {
  itemId: string
  libraryId: string
  title: string
}

/** In the row of buttons on the page of a book: the stop list, then one button for the files. Shows nothing for books of other libraries. */
export default function FreeLibraryItemButtons({ itemId, libraryId, title }: FreeLibraryItemButtonsProps) {
  const t = useTypeSafeTranslations()
  const router = useRouter()
  const { showToast } = useGlobalToast()
  const { info, run } = useItemInfo(itemId)
  const library = useFreeLibrary(libraryId)
  const [busy, setBusy] = useState(false)
  const [confirmState, setConfirmState] = useState<ConfirmState | null>(null)
  const { load, cancel, remove, hide, question } = useBookCommands(libraryId)
  const stopChoices = useStopChoices()
  const [asking, setAsking] = useState(false)
  const stopButton = useRef<HTMLButtonElement>(null)
  const size = useSize()

  const act = async (command: (lang: string) => Promise<ItemInfo | null>) => {
    setBusy(true)
    try {
      await run(command)
    } catch {
      showToast(t('FreeLibraryError_internal'), { type: 'error' })
    } finally {
      setBusy(false)
    }
  }

  /** Commands for the files say themselves how it went; then ask what is there now. */
  const files = (command: (items: string[]) => Promise<boolean>) =>
    act(async (lang) => {
      await command([itemId])
      return getItem(itemId, lang)
    })

  const askRemove = () =>
    setConfirmState({
      ...question(1, info?.size ?? 0, title),
      onConfirm: () => {
        setConfirmState(null)
        void files(remove)
      }
    })

  if (!info) return null

  const names = (wanted: StopKind) =>
    info.hide
      .filter(({ kind }) => kind === wanted)
      .map(({ name }) => name)
      .join(', ') || null
  const genres = info.hide.filter(({ kind }) => kind === 'genre').map(({ id, name }): [number, string] => [id, name])
  const choices = library
    ? stopChoices({ own: library.stops, forAll: library.stops_common, count: 1, author: names('author'), narrator: names('narrator'), genres })
    : []
  const applyStops = async (pick: StopPick) => {
    setBusy(true)
    const done = await hide([itemId], pick)
    setBusy(false)
    if (done && pick.mine.length) router.push(`/library/${libraryId}`)
    return done
  }

  const percent = info.current?.total ? Math.min(99, Math.floor((100 * info.current.done) / info.current.total)) : 0
  const eta = info.current?.eta
  const left = !eta
    ? t('FreeLibraryCardLoading', { n: percent })
    : eta < 5400
      ? t('FreeLibraryItemLoadingLeft', { n: percent, minutes: Math.max(1, Math.round(eta / 60)) })
      : t('FreeLibraryItemLoadingHours', { n: percent, hours: Math.round(eta / 3600) })
  const look = 'mx-0.5 h-11 items-center gap-2 px-3 md:h-9'

  return (
    <>
      {choices.length > 0 && (
        <Tooltip text={t('FreeLibraryAddToStopList')} position="top">
          <span className="inline-flex">
            <IconBtn
              ref={stopButton}
              size="small"
              outlined
              ariaLabel={t('FreeLibraryAddToStopList')}
              aria-haspopup="dialog"
              aria-expanded={asking}
              disabled={busy}
              onClick={() => setAsking(!asking)}
              className="mx-0.5"
            >
              visibility_off
            </IconBtn>
          </span>
        </Tooltip>
      )}
      {asking && <StopPopover choices={choices} busy={busy} anchor={stopButton} onApply={applyStops} onClose={() => setAsking(false)} />}
      {info.state === 'stub' && info.can_download && (
        <Btn size="small" disabled={busy} loading={busy} onClick={() => files(load)} className={look}>
          <span className="material-symbols text-xl" aria-hidden="true">
            download
          </span>
          {t('FreeLibraryDownloadBook')}
          <span className="text-foreground-muted">{size(info.size)}</span>
        </Btn>
      )}
      {info.state === 'audio' && info.can_remove && (
        <Btn size="small" disabled={busy} onClick={askRemove} className={`text-error! ${look}`}>
          <span className="material-symbols text-xl" aria-hidden="true">
            delete
          </span>
          {t('FreeLibraryRemoveFiles')}
        </Btn>
      )}
      {(info.state === 'loading' || info.state === 'queued') && (
        <Tooltip text={info.state === 'loading' ? left : t('FreeLibraryItemQueued', { n: info.place })} position="top">
          <LoadingButton
            percent={percent}
            text={
              info.state === 'loading' && info.current
                ? t('FreeLibraryLoadingFacts', { n: percent, done: size(info.current.done), total: size(info.current.total) })
                : t('FreeLibraryCardQueued')
            }
            disabled={busy}
            onCancel={info.can_cancel ? () => files(cancel) : undefined}
          />
        </Tooltip>
      )}
      {info.state === 'stub' && info.error && (
        <p role="status" className="text-warning ms-2 min-w-0 flex-1 basis-56 text-sm">
          {t('FreeLibraryItemFailed')}
        </p>
      )}
      {confirmState && <ConfirmDialog {...confirmState} title={t('FreeLibraryRemoveTitle')} onClose={() => setConfirmState(null)} />}
    </>
  )
}

interface LoadingButtonProps {
  percent: number
  text: string
  disabled: boolean
  /** missing: somebody else asked for the book, so there is nothing to press */
  onCancel?: () => void
}

/** Takes the place of "Download": fills with color as the files arrive, and a press cancels. */
function LoadingButton({ percent, text, disabled, onCancel }: LoadingButtonProps) {
  const t = useTypeSafeTranslations()
  const content = (
    <>
      <span aria-hidden="true" className="bg-success/45 absolute inset-y-0 start-0 transition-[width] duration-300" style={{ width: `${percent}%` }} />
      {onCancel && (
        <span className="relative flex items-center gap-2 text-sm">
          <span className="material-symbols text-xl" aria-hidden="true">
            close
          </span>
          {t('FreeLibraryCancelShort')}
        </span>
      )}
      <span className="relative text-sm tabular-nums">{text}</span>
    </>
  )
  const look =
    'border-border bg-primary relative mx-0.5 flex h-11 w-72 max-w-full items-center justify-between gap-4 overflow-hidden rounded-md border px-3 md:h-9'
  return (
    <>
      <span role="progressbar" aria-label={t('FreeLibraryProgress')} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} className="sr-only" />
      {onCancel ? (
        <button
          type="button"
          cy-id="freeLibraryCancel"
          disabled={disabled}
          onClick={onCancel}
          className={mergeClasses(look, 'hover:bg-primary-hover cursor-pointer disabled:cursor-default')}
        >
          {content}
        </button>
      ) : (
        <div className={look}>{content}</div>
      )}
    </>
  )
}
