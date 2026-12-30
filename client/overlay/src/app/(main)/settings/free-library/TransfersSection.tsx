'use client'

import { cancelDownload } from '@/components/free-library/api'
import Btn from '@/components/ui/Btn'
import TextInput from '@/components/ui/TextInput'
import ToggleSwitch from '@/components/ui/ToggleSwitch'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { type ReactNode, useCallback, useEffect, useId, useState } from 'react'
import { type FreeLibraryState, type FreeLibraryTransfers, getTransfers, type P2PSettings, send } from './freeLibraryApi'
import TransfersMonitor from './TransfersMonitor'

interface TransfersSectionProps {
  /** Runs a command and shows a refusal; resolves to false when it was refused. */
  run: (action: () => Promise<FreeLibraryState>) => Promise<boolean>
  busy: boolean
  formatSize: (megabytes: number) => string
  formatTime: (seconds: number) => string
  errorText: (code: string) => string
  /** the settings that are rarely needed */
  open: boolean
  onToggle: () => void
  /** the end of these settings */
  children: ReactNode
}

export default function TransfersSection({ run, busy, formatSize, formatTime, errorText, open: more, onToggle, children }: TransfersSectionProps) {
  const t = useTypeSafeTranslations()
  const titleId = useId()
  const [data, setData] = useState<FreeLibraryTransfers | null>(null)
  const [form, setForm] = useState<(P2PSettings & { proxy_password: string }) | null>(null)
  const [open, setOpen] = useState(false)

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
  const { total } = data

  const stop = (item: string) =>
    cancelDownload([item])
      .then(refresh)
      .catch(() => {})

  const save = async () => {
    const { proxy_password, ...rest } = form
    const keep = data.has_password && !proxy_password && !!rest.proxy_host
    if (await run(() => send('p2p', { ...rest, proxy_password: keep ? null : proxy_password }))) {
      setForm(null)
      refresh()
    }
  }

  return (
    <>
      <section className="border-border flex gap-3 border-t pt-4 pb-3">
        {/* the same place as the circles of the steps, but this is not a step: no number and never green */}
        <div
          aria-hidden="true"
          className="border-foreground-subdued bg-primary text-foreground-muted flex h-8 w-8 shrink-0 items-center justify-center rounded-full border-2"
        >
          <span className="material-symbols text-xl">check</span>
        </div>
        <div className="min-w-0 grow">
          <h2>
            <button
              type="button"
              aria-expanded={more}
              aria-controls={`${titleId}-more`}
              onClick={onToggle}
              className="hover:bg-table-row-bg-hover -mt-1 flex min-h-11 w-full cursor-pointer items-center gap-3 rounded-md px-2 py-1 text-start"
            >
              <span className="min-w-0 grow">
                <span className="block text-lg font-semibold">{t('FreeLibraryMore')}</span>
                <span className="text-foreground-muted block text-sm">{t('FreeLibraryMoreHelp')}</span>
              </span>
              <span className="material-symbols text-2xl" aria-hidden="true">
                {more ? 'expand_less' : 'expand_more'}
              </span>
            </button>
          </h2>
          {more && (
            <div id={`${titleId}-more`} className="border-border bg-primary/40 mt-2 flex flex-col gap-4 rounded-md border p-3 sm:p-4">
              <h3 className="text-lg font-semibold">{t('FreeLibrarySpeedAndQueue')}</h3>
              <div className="flex flex-wrap items-end gap-3">
                <div className="w-40">
                  <TextInput
                    label={t('FreeLibraryAtOnce')}
                    type="number"
                    min={1}
                    max={200}
                    value={form.at_once}
                    onChange={(value) => setForm({ ...form, at_once: Number(value) })}
                  />
                </div>
                <span className="text-foreground-muted min-w-0 flex-1 basis-64 py-2 text-sm">{t('FreeLibraryAtOnceHelp')}</span>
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
                <button
                  type="button"
                  aria-expanded={open}
                  onClick={() => setOpen(!open)}
                  className="flex min-h-10 cursor-pointer items-center gap-1 font-semibold"
                >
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
                          <TextInput
                            label={t('FreeLibraryProxy')}
                            value={form.proxy_host}
                            onChange={(proxy_host) => setForm({ ...form, proxy_host })}
                            trimWhitespace
                          />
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
                <Btn color="bg-success" onClick={save} loading={busy} disabled={!(form.at_once >= 1)}>
                  {t('ButtonSave')}
                </Btn>
              </div>
              {children}
            </div>
          )}
        </div>
      </section>
      <TransfersMonitor data={data} formatSize={formatSize} errorText={errorText} onCancel={stop} />
    </>
  )
}
