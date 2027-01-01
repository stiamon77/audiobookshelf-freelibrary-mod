'use client'

import Btn from '@/components/ui/Btn'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import type { TranslationKey } from '@/types/translations'
import { useLocale } from 'next-intl'
import { useCallback, useEffect, useRef, type ReactNode } from 'react'
import type { BaseLoad } from './freeLibraryApi'

/** Bytes, seconds and the time of the day, in the words of this page. */
export function useUnits() {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const size = useCallback(
    (bytes: number) => {
      const number = (value: number, digits: number) => new Intl.NumberFormat(locale, { maximumFractionDigits: digits }).format(value)
      if (bytes >= 1e9) return t('FreeLibraryGigabytes', { n: number(bytes / 1e9, 1) })
      return bytes < 1e6 ? t('FreeLibraryKilobytes', { n: number(bytes / 1e3, 0) }) : t('FreeLibraryMegabytes', { n: number(bytes / 1e6, bytes < 1e7 ? 1 : 0) })
    },
    [locale, t]
  )
  const time = useCallback(
    (seconds: number) => {
      const unit = (value: number, name: string) => new Intl.NumberFormat(locale, { style: 'unit', unit: name, unitDisplay: 'short' }).format(value)
      if (seconds < 60) return unit(Math.max(1, Math.round(seconds)), 'second')
      const minutes = Math.round(seconds / 60)
      if (minutes < 60) return unit(minutes, 'minute')
      return `${unit(Math.floor(minutes / 60), 'hour')}${minutes % 60 ? ` ${unit(minutes % 60, 'minute')}` : ''}`
    },
    [locale]
  )
  const clock = useCallback((seconds: number) => new Intl.DateTimeFormat(locale, { timeStyle: 'short' }).format(seconds * 1000), [locale])
  return { size, time, clock }
}

interface BaseProgressProps {
  base: BaseLoad
  /** what went wrong, in words */
  errorText: (code: string, params?: Record<string, string | number>) => string
  /** the file goes from this very page: it may not be closed */
  fromPage?: boolean
  busy?: boolean
  onPause: () => void
  onGo: () => void
  onForget: () => void
}

/** How the catalog is coming: how much, how fast, how long it will take, and the buttons to stop it and to go on. */
export default function BaseProgress({ base, errorText, fromPage, busy, onPause, onGo, onForget }: BaseProgressProps) {
  const t = useTypeSafeTranslations()
  const { size, time, clock } = useUnits()
  const going = base.state === 'run'
  // it has just begun: show it, if it is not on the screen
  const panel = useRef<HTMLDivElement>(null)
  const begun = useRef(base.seconds < 3)
  useEffect(() => {
    if (begun.current) panel.current?.scrollIntoView({ block: 'nearest' })
  }, [])
  const bytes = ['get', 'upload', 'copy'].includes(base.stage)
  const known = base.total > 0 && (bytes || going)
  const percent = known ? Math.min(99, Math.floor((100 * base.done) / base.total)) : null
  const title = going ? t(`FreeLibraryBase_${base.stage}` as TranslationKey) : t(`FreeLibraryBase_${base.state}` as TranslationKey)

  const facts: [string, ReactNode][] = []
  if (bytes && base.total) facts.push([t('FreeLibraryBaseCame'), t('FreeLibraryLoadingOf', { done: size(base.done), total: size(base.total) })])
  if (going && bytes && base.stage !== 'copy') {
    facts.push([t('FreeLibraryBaseSpeed'), base.speed > 1000 ? t('FreeLibraryBasePerSecond', { size: size(base.speed) }) : '–'])
    facts.push([t('FreeLibraryBaseLeft'), base.eta === null ? '–' : time(base.eta)])
  }
  if (base.parts) facts.push([t('FreeLibraryBaseParts'), t('FreeLibraryBaseOf', { done: base.parts[0], total: base.parts[1] })])
  if (going && base.stage === 'get' && base.peers !== null) facts.push([t('FreeLibraryBasePeers'), base.peers])
  if (base.reused > 0) facts.push([t('FreeLibraryBaseReused'), size(base.reused)])
  if (base.seconds > 3) facts.push([t('FreeLibraryBaseSpent'), time(base.seconds)])

  return (
    <div ref={panel} cy-id="freeLibraryBase" className="border-border bg-primary/40 flex scroll-my-4 flex-col gap-2 rounded-md border p-3">
      <div className="flex items-baseline justify-between gap-3">
        <p role="status" className="font-semibold">
          {title}
        </p>
        {percent !== null && <span className="tabular-nums">{percent}%</span>}
      </div>
      {(going || percent !== null) && (
        <div
          role="progressbar"
          aria-label={title}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent ?? undefined}
          className="bg-track-bg h-2 w-full overflow-hidden rounded-full"
        >
          <div
            className={mergeClasses(
              'h-full transition-[width] duration-500 motion-reduce:transition-none',
              going ? 'bg-success' : 'bg-foreground-muted',
              percent === null && 'animate-pulse motion-reduce:animate-none'
            )}
            style={{ width: `${percent ?? 100}%`, opacity: percent === null ? 0.5 : 1 }}
          />
        </div>
      )}
      {facts.length > 0 && (
        <dl className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
          {facts.map(([name, value]) => (
            <div key={name} className="flex gap-1.5">
              <dt className="text-foreground-muted">{name}</dt>
              <dd className="tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
      )}
      {base.error && (
        <p className={base.state === 'failed' ? 'text-error' : 'text-warning'}>
          {errorText(base.error, base.params)} {base.at !== null && t('FreeLibraryBaseAgain', { time: clock(base.at) })}
        </p>
      )}
      {going && bytes && <p className="text-foreground-muted text-sm">{t(fromPage ? 'FreeLibraryBaseStay' : 'FreeLibraryBaseLeave')}</p>}
      {(bytes || base.state !== 'run' || base.stage === 'find') && (
        <div className="flex flex-wrap gap-2">
          {going ? (
            <Btn size="small" onClick={onPause} disabled={busy}>
              {t('FreeLibraryBaseStop')}
            </Btn>
          ) : (
            <>
              <Btn size="small" color="bg-success" onClick={onGo} disabled={busy}>
                {t(base.url === 'up' && base.state === 'failed' ? 'FreeLibraryPickFile' : base.state === 'paused' ? 'FreeLibraryBaseGo' : 'FreeLibraryBaseNow')}
              </Btn>
              <Btn size="small" onClick={onForget} disabled={busy}>
                {t(base.done > 0 ? 'FreeLibraryBaseForget' : 'FreeLibraryBaseHide')}
              </Btn>
            </>
          )}
        </div>
      )}
    </div>
  )
}
