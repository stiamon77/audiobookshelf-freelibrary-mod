'use client'

import Btn from '@/components/ui/Btn'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import { useId, useState } from 'react'
import type { FreeLibraryTransfer, FreeLibraryTransfers } from './freeLibraryApi'

const SHOWN = 20
const TABS = ['all', 'loading', 'queued', 'shared', 'failed'] as const
type Tab = (typeof TABS)[number]

const ICONS: Record<FreeLibraryTransfer['state'], [icon: string, tone: string]> = {
  loading: ['downloading', 'text-info'],
  queued: ['schedule', 'text-foreground-muted'],
  failed: ['cancel', 'text-error'],
  shared: ['upload', 'text-success'],
  checking: ['fact_check', 'text-foreground-muted'],
  preparing: ['pending', 'text-foreground-muted'],
  error: ['cancel', 'text-error']
}

interface TransfersMonitorProps {
  data: FreeLibraryTransfers
  formatSize: (megabytes: number) => string
  formatTime: (seconds: number) => string
  errorText: (code: string) => string
  onPause: (paused: boolean) => void
  busy: boolean
  onCancel: (item: string, text: boolean) => void
}

/** What is downloaded, what waits and what is shared, in one list. */
export default function TransfersMonitor({ data, formatSize, formatTime, errorText, onPause, busy, onCancel }: TransfersMonitorProps) {
  const t = useTypeSafeTranslations()
  const titleId = useId()
  const [tab, setTab] = useState<Tab>('all')
  const [all, setAll] = useState(false)

  const bytes = (n: number) => formatSize(n / 1e6)
  const speed = (n: number) => t('FreeLibrarySpeed', { size: bytes(n) })
  const left = (seconds: number | null | undefined) => {
    if (seconds === null || seconds === undefined) return null
    if (seconds < 60) return t('FreeLibrarySeconds', { n: seconds })
    if (seconds < 5400) return t('FreeLibraryMinutes', { n: Math.round(seconds / 60) })
    return t('FreeLibraryHours', { n: Math.round(seconds / 3600) })
  }

  const counts: Record<Tab, number> = {
    all: data.loading.length + data.queued_count + data.shared_count + data.failed.length,
    loading: data.loading.length,
    queued: data.queued_count,
    shared: data.shared_count,
    failed: data.failed.length
  }
  const tabs = TABS.filter((name) => name !== 'failed' || counts.failed > 0)
  const current = tabs.includes(tab) ? tab : 'all'
  const lines = current === 'all' ? [...data.loading, ...data.queued, ...data.failed, ...data.shared] : data[current]
  const rows = all ? lines : lines.slice(0, SHOWN)

  const facts: [string, string][] = [
    [t('FreeLibraryDown'), speed(data.down)],
    [t('FreeLibraryUp'), speed(data.total.up ?? 0)],
    [t('FreeLibraryPeers'), data.total.peers ? t('FreeLibraryPeersEncrypted', { n: data.total.peers, encrypted: data.total.encrypted }) : '0'],
    [t('FreeLibraryUploaded'), bytes(data.uploaded)]
  ]

  /** Nobody who has it is found yet: a percentage would say that it goes on, but slowly */
  const searching = (row: FreeLibraryTransfer) => row.state === 'loading' && row.source !== null && !row.done && !row.speed && !row.peers
  const { dht, proxy_host: proxy, interface: way } = data.settings
  const lonely = !dht && !proxy && !data.vpn.includes(way) && (data.loading.some(searching) || data.failed.some((row) => row.error === 'nobody_shares'))

  const details = (row: FreeLibraryTransfer) => {
    if (row.state === 'loading') {
      if (searching(row)) return []
      return [
        row.source === 'p2p' ? t('FreeLibraryFromPeers', { n: row.peers ?? 0 }) : row.source,
        row.total ? t('FreeLibraryDoneOf', { done: bytes(row.done ?? 0), total: bytes(row.total) }) : null,
        row.speed ? speed(row.speed) : null,
        left(row.eta)
      ]
    }
    if (row.state === 'queued') return [row.size ? bytes(row.size) : null, row.same ? t('FreeLibraryQueuedSame') : null]
    if (row.state === 'failed') return [errorText(row.error ?? 'internal'), row.again ? t('FreeLibraryAgainAt', { time: formatTime(row.again) }) : null]
    return [
      t('FreeLibraryPeersCount', { n: row.peers ?? 0 }),
      t('FreeLibraryUpSpeed', { speed: speed(row.up ?? 0) }),
      t('FreeLibraryGiven', { size: bytes(row.total ?? 0) })
    ]
  }

  return (
    <section aria-labelledby={titleId} className="border-border flex flex-col gap-4 border-t pt-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id={titleId} className="text-lg font-semibold">
          {t('FreeLibraryTransfers')}
        </h2>
        <Btn size="small" color={data.paused ? 'bg-success' : undefined} loading={busy} onClick={() => onPause(!data.paused)}>
          <span className="material-symbols me-1.5 text-xl" aria-hidden="true">
            {data.paused ? 'play_arrow' : 'pause'}
          </span>
          {t(data.paused ? 'FreeLibraryResumeLoads' : 'FreeLibraryPauseLoads')}
        </Btn>
      </div>
      {data.paused && (
        <p role="status" className="border-warning/50 flex items-start gap-2 rounded-md border p-3">
          <span className="material-symbols text-warning text-xl" aria-hidden="true">
            pause_circle
          </span>
          {t('FreeLibraryPausedHelp')}
        </p>
      )}
      {data.error && <p className="text-error">{errorText(data.error === 'no_libtorrent' ? 'no_libtorrent' : 'internal')}</p>}
      <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {facts.map(([name, value]) => (
          <div key={name} className="border-border bg-primary/40 rounded-md border p-3">
            <dt className="text-foreground-muted text-sm">{name}</dt>
            <dd className="text-lg tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>

      {lonely && <p className="border-warning/50 rounded-md border p-3 text-sm">{t('FreeLibraryDhtOff')}</p>}

      <div role="group" aria-label={t('FreeLibraryState')} className="flex flex-wrap gap-2">
        {tabs.map((name) => (
          <button
            key={name}
            type="button"
            aria-pressed={current === name}
            onClick={() => setTab(name)}
            className={mergeClasses(
              'border-border flex h-10 cursor-pointer items-center gap-2 rounded-md border px-3',
              current === name ? 'bg-button-selected-bg' : 'bg-primary'
            )}
          >
            {t(`FreeLibraryTab_${name}`)}
            <span className="text-foreground-muted tabular-nums">{counts[name]}</span>
          </button>
        ))}
      </div>
      {current === 'queued' && counts.queued > 0 && (
        <p className="text-foreground-muted text-sm">{t('FreeLibraryQueueSize', { size: bytes(data.queued_size) })}</p>
      )}
      {current === 'shared' && <p className="text-foreground-muted text-sm">{t('FreeLibrarySharedHelp')}</p>}

      {rows.length === 0 ? (
        <p className="text-foreground-muted">{t(`FreeLibraryEmpty_${current}`)}</p>
      ) : (
        <ul className="border-border divide-border divide-y rounded-md border">
          {rows.map((row) => {
            const [icon, tone] = ICONS[row.state]
            const percent = row.total && row.done !== undefined ? Math.min(100, Math.floor((100 * row.done) / row.total)) : 0
            const loading = row.state === 'loading'
            return (
              <li key={`${row.state}-${row.kind}-${row.id}`} className="flex flex-col gap-1.5 px-3 py-2">
                <div className="flex flex-col gap-x-4 sm:flex-row sm:items-baseline sm:justify-between">
                  <p className="min-w-0 break-words">
                    <span className="font-semibold">{row.title}</span>
                    {(row.kind || row.who) && <span className="text-foreground-muted text-sm"> · {row.kind ? t('FreeLibraryTransferText') : row.who}</span>}
                  </p>
                  <p className="flex shrink-0 items-center gap-1.5 text-sm">
                    <span className={mergeClasses('material-symbols text-lg', tone)} aria-hidden="true">
                      {icon}
                    </span>
                    {searching(row) ? t('FreeLibrarySearching') : t(`FreeLibraryState_${row.state}`)}
                    {loading && !searching(row) && <span className="tabular-nums">{t('FreeLibraryPercentOf', { n: percent })}</span>}
                  </p>
                </div>
                {loading && (
                  <div
                    role="progressbar"
                    aria-label={row.title}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={percent}
                    className="bg-track-bg h-1.5 overflow-hidden rounded-full"
                  >
                    <div className="bg-success h-full transition-[width] duration-300" style={{ width: `${percent}%` }} />
                  </div>
                )}
                <div className="flex items-center justify-between gap-4">
                  <p className="text-foreground-muted min-w-0 text-sm tabular-nums">{details(row).filter(Boolean).join(' · ')}</p>
                  {(loading || row.state === 'queued') && row.item && (
                    <button
                      type="button"
                      aria-label={t('FreeLibraryCancelNamed', { title: row.title })}
                      onClick={() => onCancel(row.item!, row.kind === 'text')}
                      className="min-h-11 shrink-0 cursor-pointer text-sm underline md:min-h-8"
                    >
                      {t('FreeLibraryCancelShort')}
                    </button>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      )}
      {lines.length > SHOWN && (
        <div>
          <Btn size="small" onClick={() => setAll(!all)}>
            {all ? t('FreeLibraryShowLess') : t('FreeLibraryShowAll', { n: lines.length })}
          </Btn>
        </div>
      )}
    </section>
  )
}
