'use client'

import Btn from '@/components/ui/Btn'
import ConfirmDialog, { type ConfirmState } from '@/components/widgets/ConfirmDialog'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useLocale } from 'next-intl'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { getItem, type ItemInfo, setStop, type StopEntry, waitForStops } from './api'
import { MyStars } from './FreeLibraryBookStars'
import { useItemInfo } from './itemInfo'
import { useBookCommands, useSize } from './useBookCommands'

/** On the page of a book: is the audio here, a rating for the recording, "hide". Shows nothing for books of other libraries. */
export default function FreeLibraryItemPanel({ itemId, libraryId, title }: { itemId: string; libraryId: string; title: string }) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const router = useRouter()
  const { showToast } = useGlobalToast()
  const { info, run } = useItemInfo(itemId)
  const [busy, setBusy] = useState(false)
  const [hiding, setHiding] = useState(false)
  const [confirmState, setConfirmState] = useState<ConfirmState | null>(null)
  const { load, cancel, remove, question } = useBookCommands(libraryId)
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

  /** Commands for the files say themselves how it went; the block then asks what is there now. */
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

  const hide = async (entry: StopEntry) => {
    setBusy(true)
    try {
      await setStop(entry, true, false, locale)
      await waitForStops()
      showToast(t('FreeLibraryHidden', { name: entry.name }), { type: 'success' })
      router.push(`/library/${libraryId}`)
      router.refresh()
    } catch {
      showToast(t('FreeLibraryError_internal'), { type: 'error' })
      setBusy(false)
    }
  }

  if (!info) return null
  const percent = info.current?.total ? Math.min(99, Math.floor((100 * info.current.done) / info.current.total)) : 0
  const status = {
    audio: t('FreeLibraryItemAudio'),
    stub: info.error ? t('FreeLibraryItemFailed') : t('FreeLibraryItemStub'),
    queued: t('FreeLibraryItemQueued', { n: info.place }),
    loading: !info.current?.eta
      ? t('FreeLibraryCardLoading', { n: percent })
      : info.current.eta < 5400
        ? t('FreeLibraryItemLoadingLeft', { n: percent, minutes: Math.max(1, Math.round(info.current.eta / 60)) })
        : t('FreeLibraryItemLoadingHours', { n: percent, hours: Math.round(info.current.eta / 3600) })
  }[info.state]

  return (
    <section aria-label={t('HeaderFreeLibrary')} className="border-border bg-primary/40 mt-6 flex flex-col gap-4 rounded-md border p-3 sm:p-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <p role="status" className="min-w-0 flex-1 basis-48">
          {status} {info.state !== 'loading' && <span className="text-foreground-muted whitespace-nowrap">{size(info.size)}</span>}
        </p>
        {info.state === 'stub' && info.can_download && (
          <Btn size="small" disabled={busy} loading={busy} onClick={() => files(load)} className="min-h-11 items-center gap-2 md:min-h-9">
            <span className="material-symbols -ms-1 text-xl" aria-hidden="true">
              download
            </span>
            {t('FreeLibraryDownloadBook')}
          </Btn>
        )}
        {info.state === 'audio' && info.can_remove && (
          <Btn size="small" disabled={busy} onClick={askRemove} className="text-error! min-h-11 items-center gap-2 md:min-h-9">
            <span className="material-symbols -ms-1 text-xl" aria-hidden="true">
              delete
            </span>
            {t('FreeLibraryRemoveFiles')}
          </Btn>
        )}
        {(info.state === 'loading' || info.state === 'queued') && (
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
        )}
      </div>
      {confirmState && <ConfirmDialog {...confirmState} title={t('FreeLibraryRemoveTitle')} onClose={() => setConfirmState(null)} />}
      {info.book && info.voice && (
        <div className="flex flex-wrap gap-x-10 gap-y-3">
          <MyStars itemId={itemId} kind="book" mark={info.book} withAverage size="-ms-1 text-4xl md:text-3xl" />
          <MyStars itemId={itemId} kind="voice" mark={info.voice} withAverage size="-ms-1 text-4xl md:text-3xl" />
        </div>
      )}
      {info.hide.length > 0 && (
        <div>
          <button
            type="button"
            aria-expanded={hiding}
            onClick={() => setHiding(!hiding)}
            className="flex min-h-10 cursor-pointer items-center gap-1 text-sm font-semibold"
          >
            {t('FreeLibraryHide')}
            <span className="material-symbols text-xl" aria-hidden="true">
              {hiding ? 'expand_less' : 'expand_more'}
            </span>
          </button>
          {hiding && (
            <>
              <p className="text-foreground-muted mb-2 text-sm">
                {t('FreeLibraryStopHelp')}{' '}
                <Link href="/account/free-library" className="text-foreground underline">
                  {t('FreeLibraryStopsOpen')}
                </Link>
              </p>
              <div className="flex flex-wrap gap-2">
                {info.hide.map((entry) => (
                  <Btn key={`${entry.kind}-${entry.id}`} size="small" disabled={busy} onClick={() => hide(entry)}>
                    {t(`FreeLibraryHide_${entry.kind}`, { name: entry.name })}
                  </Btn>
                ))}
              </div>
            </>
          )}
        </div>
      )}
    </section>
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
        <span className="relative flex items-center gap-2 font-semibold">
          <span className="material-symbols text-xl" aria-hidden="true">
            close
          </span>
          {t('FreeLibraryCancelShort')}
        </span>
      )}
      <span className="relative text-sm tabular-nums">{text}</span>
    </>
  )
  const look = 'border-border bg-primary relative flex min-h-11 w-full items-center justify-between gap-4 overflow-hidden rounded-md border px-3 sm:w-80'
  return (
    <>
      <span role="progressbar" aria-label={t('FreeLibraryProgress')} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} className="sr-only" />
      {onCancel ? (
        <button
          type="button"
          cy-id="freeLibraryCancel"
          disabled={disabled}
          onClick={onCancel}
          className={`${look} hover:bg-primary-hover cursor-pointer disabled:cursor-default`}
        >
          {content}
        </button>
      ) : (
        <div className={look}>{content}</div>
      )}
    </>
  )
}
