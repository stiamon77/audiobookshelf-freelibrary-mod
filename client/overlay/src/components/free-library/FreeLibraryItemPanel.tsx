'use client'

import Btn from '@/components/ui/Btn'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useLocale } from 'next-intl'
import { useRouter } from 'next/navigation'
import { useCallback, useEffect, useState } from 'react'
import { download, getItem, type ItemInfo, rate, setStop, type StopEntry, waitForStops } from './api'
import RatingRow from './RatingRow'

/** On the page of a book: is the audio here, ratings, "hide". Shows nothing for books of other libraries. */
export default function FreeLibraryItemPanel({ itemId, libraryId }: { itemId: string; libraryId: string }) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const router = useRouter()
  const { showToast } = useGlobalToast()
  const [info, setInfo] = useState<ItemInfo | null>(null)
  const [busy, setBusy] = useState(false)
  const [hiding, setHiding] = useState(false)

  const shown = info !== null
  const waiting = shown && info.state !== 'audio'
  useEffect(() => {
    let active = true
    const load = () => {
      if (document.hidden) return
      getItem(itemId, locale)
        .then((next) => active && setInfo(next))
        .catch(() => {})
    }
    if (!shown) load()
    const timer = waiting ? setInterval(load, 4000) : null
    return () => {
      active = false
      if (timer) clearInterval(timer)
    }
  }, [itemId, locale, shown, waiting])

  const run = useCallback(
    async (action: () => Promise<ItemInfo | null>) => {
      setBusy(true)
      try {
        setInfo(await action())
      } catch {
        showToast(t('FreeLibraryError_internal'), { type: 'error' })
      } finally {
        setBusy(false)
      }
    },
    [showToast, t]
  )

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
    audio: '',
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
      {waiting && (
        <div className="flex flex-wrap items-center gap-3">
          <p role="status" className="min-w-0 flex-1 basis-48">
            {status}
          </p>
          {info.state === 'stub' && info.can_download && (
            <Btn size="small" disabled={busy} onClick={() => run(() => download(itemId, locale))}>
              {t('FreeLibraryDownloadBook')}
            </Btn>
          )}
          {info.state === 'loading' && (
            <div
              role="progressbar"
              aria-label={status}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={percent}
              className="bg-track-bg h-1.5 w-full rounded-full"
            >
              <div className="bg-success h-full rounded-full transition-[width] duration-300" style={{ width: `${percent}%` }} />
            </div>
          )}
        </div>
      )}
      {info.community.length > 0 && (
        <p className="text-sm">
          {info.community
            .map((x) => t('FreeLibraryCommunityMark', { source: x.source, rating: new Intl.NumberFormat(locale).format(x.rating), votes: x.votes }))
            .join(' · ')}
        </p>
      )}
      {info.book && (
        <RatingRow label={t('FreeLibraryMyBook')} mark={info.book} disabled={busy} onRate={(value) => run(() => rate(itemId, 'book', value, locale))} />
      )}
      {info.voice && (
        <RatingRow label={t('FreeLibraryMyVoice')} mark={info.voice} disabled={busy} onRate={(value) => run(() => rate(itemId, 'voice', value, locale))} />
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
              <p className="text-foreground-muted mb-2 text-sm">{t('FreeLibraryHideHelp')}</p>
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
