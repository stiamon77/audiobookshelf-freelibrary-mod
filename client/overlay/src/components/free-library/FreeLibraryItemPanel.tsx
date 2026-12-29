'use client'

import { FreeLibraryError } from '@/app/(main)/settings/free-library/freeLibraryApi'
import Btn from '@/components/ui/Btn'
import ConfirmDialog from '@/components/widgets/ConfirmDialog'
import { useGlobalToast } from '@/contexts/ToastContext'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import type { TranslationKey } from '@/types/translations'
import { useLocale } from 'next-intl'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { download, type ItemInfo, rate, removeFiles, setStop, type StopEntry, waitForStops } from './api'
import { useItemInfo } from './itemInfo'
import Stars from './Stars'

/** On the page of a book: is the audio here, a rating for the recording, "hide". Shows nothing for books of other libraries. */
export default function FreeLibraryItemPanel({ itemId, libraryId, title }: { itemId: string; libraryId: string; title: string }) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const router = useRouter()
  const { showToast } = useGlobalToast()
  const { info, run } = useItemInfo(itemId)
  const [busy, setBusy] = useState(false)
  const [hiding, setHiding] = useState(false)
  const [removing, setRemoving] = useState(false)

  const act = async (command: (lang: string) => Promise<ItemInfo | null>) => {
    setBusy(true)
    try {
      await run(command)
    } catch (error) {
      const code = error instanceof FreeLibraryError && ['now_playing', 'busy'].includes(error.code) ? error.code : 'internal'
      showToast(t(`FreeLibraryError_${code}` as TranslationKey), { type: 'error' })
    } finally {
      setBusy(false)
    }
  }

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
  const number = (value: number, digits: number) => new Intl.NumberFormat(locale, { maximumFractionDigits: digits }).format(value)
  const size = info.size >= 1e9 ? t('FreeLibraryGigabytes', { n: number(info.size / 1e9, 1) }) : t('FreeLibraryMegabytes', { n: number(info.size / 1e6, 0) })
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
          {status} {(info.state === 'stub' || info.state === 'audio') && <span className="text-foreground-muted whitespace-nowrap">{size}</span>}
        </p>
        {info.state === 'stub' && info.can_download && (
          <Btn
            size="small"
            disabled={busy}
            loading={busy}
            onClick={() => act((lang) => download(itemId, lang))}
            className="min-h-11 items-center gap-2 md:min-h-9"
          >
            <span className="material-symbols -ms-1 text-xl" aria-hidden="true">
              download
            </span>
            {t('FreeLibraryDownloadBook')}
          </Btn>
        )}
        {info.state === 'audio' && info.can_remove && (
          <Btn size="small" disabled={busy} onClick={() => setRemoving(true)} className="text-error! min-h-11 items-center gap-2 md:min-h-9">
            <span className="material-symbols -ms-1 text-xl" aria-hidden="true">
              delete
            </span>
            {t('FreeLibraryRemoveFiles')}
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
      <ConfirmDialog
        isOpen={removing}
        title={t('FreeLibraryRemoveTitle')}
        message={
          <>
            <p>{t('FreeLibraryRemoveConfirm', { title, size })}</p>
            <p className="text-foreground-muted mt-2 text-base">{t('FreeLibraryRemoveKeeps')}</p>
          </>
        }
        yesButtonText={t('FreeLibraryRemove')}
        yesButtonClassName="bg-error text-error-foreground"
        processing={busy}
        onClose={() => setRemoving(false)}
        onConfirm={() =>
          act(async (lang) => {
            const next = await removeFiles(itemId, lang)
            showToast(t('FreeLibraryRemoved', { title }), { type: 'success' })
            return next
          }).then(() => setRemoving(false))
        }
      />
      {info.voice && (
        <div>
          <p className="text-sm">
            <span className="font-semibold">{t('FreeLibraryMyVoice')}</span>
            <span className="text-foreground-muted">
              {' · '}
              {info.voice.average
                ? t('FreeLibraryAverage', {
                    rating: new Intl.NumberFormat(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(info.voice.average),
                    votes: info.voice.votes
                  })
                : t('FreeLibraryNoVotes')}
            </span>
          </p>
          <Stars
            label={t('FreeLibraryMyVoice')}
            value={info.voice.mine}
            disabled={busy}
            onRate={(value) => act((lang) => rate(itemId, 'voice', value, lang))}
            className="-ms-1 text-4xl md:text-3xl"
          />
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
