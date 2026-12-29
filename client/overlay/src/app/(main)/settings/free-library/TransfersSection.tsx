'use client'

import Btn from '@/components/ui/Btn'
import TextInput from '@/components/ui/TextInput'
import ToggleSwitch from '@/components/ui/ToggleSwitch'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import { useCallback, useEffect, useId, useState } from 'react'
import { type FreeLibraryState, type FreeLibraryTransfers, getTransfers, type P2PSettings, send } from './freeLibraryApi'

interface TransfersSectionProps {
  /** Runs a command and shows a refusal; resolves to false when it was refused. */
  run: (action: () => Promise<FreeLibraryState>) => Promise<boolean>
  busy: boolean
  formatSize: (megabytes: number) => string
  formatTime: (seconds: number) => string
}

const SHOWN = 10

export default function TransfersSection({ run, busy, formatSize, formatTime }: TransfersSectionProps) {
  const t = useTypeSafeTranslations()
  const titleId = useId()
  const [data, setData] = useState<FreeLibraryTransfers | null>(null)
  const [form, setForm] = useState<(P2PSettings & { proxy_password: string }) | null>(null)
  const [open, setOpen] = useState(false)
  const [all, setAll] = useState(false)

  const refresh = useCallback(async () => {
    try {
      const next = await getTransfers()
      setData(next)
      setForm((current) => current ?? { ...next.settings, proxy_password: '' })
    } catch {
      // the page above already says that the module is not answering
    }
  }, [])

  useEffect(() => {
    const first = setTimeout(refresh, 0)
    const timer = setInterval(refresh, 2000)
    return () => {
      clearTimeout(first)
      clearInterval(timer)
    }
  }, [refresh])

  if (!data || !form) return null

  const megabytes = (bytes: number) => bytes / 1e6
  const speed = (bytes: number) => t('FreeLibrarySpeed', { size: formatSize(megabytes(bytes)) })
  const left = (seconds: number | null) => {
    if (seconds === null) return '—'
    if (seconds < 60) return t('FreeLibrarySeconds', { n: seconds })
    if (seconds < 5400) return t('FreeLibraryMinutes', { n: Math.round(seconds / 60) })
    return t('FreeLibraryHours', { n: Math.round(seconds / 3600) })
  }

  const { current, total } = data
  const percent = current?.total ? Math.min(100, Math.round((100 * current.done) / current.total)) : 0
  const rows = all ? data.shared : data.shared.slice(0, SHOWN)
  const facts: [string, string][] = [
    [t('FreeLibraryDown'), speed(current?.speed ?? 0)],
    [t('FreeLibraryUp'), speed(total.up ?? 0)],
    [t('FreeLibraryPeers'), total.peers ? t('FreeLibraryPeersEncrypted', { n: total.peers, encrypted: total.encrypted }) : '0'],
    [t('FreeLibraryUploaded'), formatSize(megabytes(data.uploaded))]
  ]

  const save = async () => {
    const { proxy_password, ...rest } = form
    const keep = data.has_password && !proxy_password && !!rest.proxy_host
    if (await run(() => send('p2p', { ...rest, proxy_password: keep ? null : proxy_password }))) {
      setForm(null)
      refresh()
    }
  }

  return (
    <section aria-labelledby={titleId} className="border-border mb-5 flex flex-col gap-4 border-t pt-4">
      <h2 id={titleId} className="text-lg font-semibold">
        {t('FreeLibraryTransfers')}
      </h2>
      {data.error && <p className="text-error">{t(data.error === 'no_libtorrent' ? 'FreeLibraryError_no_libtorrent' : 'FreeLibraryError_internal')}</p>}

      <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {facts.map(([name, value]) => (
          <div key={name} className="border-border bg-primary/40 rounded-md border p-3">
            <dt className="text-foreground-muted text-sm">{name}</dt>
            <dd className="text-lg tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>

      {current && (
        <div className="flex flex-col gap-1.5">
          <p className="flex flex-wrap justify-between gap-x-4">
            <span className="min-w-0 font-semibold break-words">{current.title}</span>
            <span className="text-foreground-muted tabular-nums">
              {t('FreeLibraryCurrentLine', {
                source: current.source === 'p2p' ? t('FreeLibraryFromPeers', { n: current.peers }) : (current.source ?? '…'),
                done: formatSize(megabytes(current.done)),
                total: formatSize(megabytes(current.total)),
                left: formatSize(megabytes(current.left)),
                time: left(current.eta)
              })}
            </span>
          </p>
          <div
            role="progressbar"
            aria-label={current.title}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
            className="bg-track-bg h-1.5 overflow-hidden rounded-full"
          >
            <div className="bg-success h-full transition-[width] duration-300" style={{ width: `${percent}%` }} />
          </div>
        </div>
      )}
      <p className="text-foreground-muted">
        {data.queue_count
          ? t('FreeLibraryQueue', {
              n: data.queue_count,
              size: formatSize(megabytes(data.queue_size)),
              titles: data.queue
                .slice(0, 3)
                .map((item) => item.title)
                .join(', ')
            })
          : t('FreeLibraryQueueEmpty')}
      </p>

      <div>
        <h3 className="mb-1 font-semibold">{t('FreeLibraryShared', { n: data.shared_count })}</h3>
        <p className="text-foreground-muted mb-2 text-sm">
          {t('FreeLibrarySharedHelp')}
          {data.preparing > 0 && ` ${t('FreeLibraryPreparing', { n: data.preparing })}`}
        </p>
        {rows.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm tabular-nums">
              <thead className="bg-table-header-bg text-start">
                <tr>
                  <th className="p-2 text-start font-semibold">{t('LabelTitle')}</th>
                  <th className="hidden p-2 text-start font-semibold sm:table-cell">{t('FreeLibraryState')}</th>
                  <th className="p-2 text-end font-semibold">{t('FreeLibraryPeers')}</th>
                  <th className="hidden p-2 text-end font-semibold sm:table-cell">{t('FreeLibraryUp')}</th>
                  <th className="p-2 text-end font-semibold">{t('FreeLibraryUploaded')}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id} className="even:bg-table-row-bg-even">
                    <td className="p-2">
                      {row.title}
                      {row.state !== 'shared' && <span className="text-foreground-muted block sm:hidden">{t(`FreeLibraryState_${row.state}`)}</span>}
                    </td>
                    <td className={mergeClasses('hidden p-2 sm:table-cell', row.state === 'error' && 'text-error')}>{t(`FreeLibraryState_${row.state}`)}</td>
                    <td className="p-2 text-end">{row.peers}</td>
                    <td className="hidden p-2 text-end whitespace-nowrap sm:table-cell">{speed(row.up)}</td>
                    <td className="p-2 text-end whitespace-nowrap">{formatSize(megabytes(row.total))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data.shared.length > SHOWN && (
          <Btn size="small" className="mt-2" onClick={() => setAll(!all)}>
            {all ? t('FreeLibraryShowLess') : t('FreeLibraryShowAll', { n: data.shared.length })}
          </Btn>
        )}
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <div className="w-40">
          <TextInput
            label={t('FreeLibraryLimitDown')}
            type="number"
            min={0}
            step={0.1}
            value={form.down_mb}
            onChange={(value) => setForm({ ...form, down_mb: Number(value) })}
          />
        </div>
        <div className="w-40">
          <TextInput
            label={t('FreeLibraryLimitUp')}
            type="number"
            min={0}
            step={0.1}
            value={form.up_mb}
            onChange={(value) => setForm({ ...form, up_mb: Number(value) })}
          />
        </div>
        <span className="text-foreground-muted py-2 text-sm">{t('FreeLibraryLimitHelp')}</span>
      </div>

      <div>
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex min-h-10 cursor-pointer items-center gap-1 font-semibold">
          {t('FreeLibraryPrivacy')}
          <span className="material-symbols text-xl" aria-hidden="true">
            {open ? 'expand_less' : 'expand_more'}
          </span>
        </button>
        <p className="text-foreground-muted text-sm">{t('FreeLibraryPrivacyHelp')}</p>
        {open && (
          <div className="border-border bg-primary/40 mt-3 flex flex-col gap-4 rounded-md border p-3 sm:p-4">
            <div>
              <ToggleSwitch
                label={t('FreeLibraryDht')}
                value={!form.proxy_host && (form.dht || data.vpn.includes(form.interface))}
                disabled={!!form.proxy_host || data.vpn.includes(form.interface)}
                onChange={(dht) => setForm({ ...form, dht })}
              />
              <p className="text-foreground-muted ps-11 text-sm">{t('FreeLibraryDhtHelp')}</p>
            </div>
            <div>
              <label htmlFor={`${titleId}-interface`} className="text-sm font-semibold">
                {t('FreeLibraryInterface')}
              </label>
              <select
                id={`${titleId}-interface`}
                value={form.interface}
                onChange={(event) => setForm({ ...form, interface: event.target.value })}
                className="bg-primary border-border block h-10 w-full max-w-80 rounded-md border px-2"
              >
                <option value="">{t('FreeLibraryAnyInterface')}</option>
                {[...new Set([...data.interfaces, ...(form.interface ? [form.interface] : [])])].map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
              <p className="text-foreground-muted mt-1 text-sm">{t('FreeLibraryInterfaceHelp')}</p>
            </div>
            <div>
              <div className="flex flex-wrap gap-3">
                <div className="w-full sm:w-64">
                  <TextInput label={t('FreeLibraryProxy')} value={form.proxy_host} onChange={(proxy_host) => setForm({ ...form, proxy_host })} trimWhitespace />
                </div>
                <div className="w-28">
                  <TextInput
                    label={t('FreeLibraryProxyPort')}
                    type="number"
                    value={form.proxy_port}
                    onChange={(value) => setForm({ ...form, proxy_port: Number(value) })}
                  />
                </div>
                <div className="w-full sm:w-48">
                  <TextInput label={t('FreeLibraryProxyUser')} value={form.proxy_user} onChange={(proxy_user) => setForm({ ...form, proxy_user })} />
                </div>
                <div className="w-full sm:w-48">
                  <TextInput
                    label={t('FreeLibraryProxyPassword')}
                    type="password"
                    autocomplete="new-password"
                    value={form.proxy_password}
                    placeholder={data.has_password ? '••••••••' : undefined}
                    onChange={(proxy_password) => setForm({ ...form, proxy_password })}
                  />
                </div>
              </div>
              <p className="text-foreground-muted mt-1 text-sm">{t('FreeLibraryProxyHelp')}</p>
            </div>
            <div className="flex flex-wrap items-end gap-3">
              <div className="w-32">
                <TextInput
                  label={t('FreeLibraryPort')}
                  type="number"
                  min={1024}
                  max={65535}
                  value={form.port}
                  onChange={(value) => setForm({ ...form, port: Number(value) })}
                />
              </div>
              <span className="text-foreground-muted py-2 text-sm">
                {total.incoming ? t('FreeLibraryPortOpen') : t('FreeLibraryPortUnknown', { port: data.settings.port })}
              </span>
            </div>
            <p className="text-foreground-muted text-sm">
              {total.listen_error
                ? t('FreeLibraryListenError', { error: total.listen_error })
                : total.tracker
                  ? t('FreeLibraryTrackerSeen', { time: formatTime(total.tracker) })
                  : t('FreeLibraryTrackerNone')}
            </p>
          </div>
        )}
      </div>
      <div>
        <Btn color="bg-success" onClick={save} loading={busy}>
          {t('ButtonSave')}
        </Btn>
      </div>
    </section>
  )
}
