'use client'

import { getStops, searchStops, setStop, type StopEntry, type StopLists, waitForStops } from '@/components/free-library/api'
import Btn from '@/components/ui/Btn'
import TextInput from '@/components/ui/TextInput'
import ToggleButtonGroup from '@/components/ui/ToggleButtonGroup'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useLocale } from 'next-intl'
import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { useEffect, useState } from 'react'

const KINDS = ['genre', 'author', 'narrator', 'book'] as const
const same = (a: StopEntry) => (b: StopEntry) => a.kind === b.kind && a.id === b.id

export default function StopListClient() {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const router = useRouter()
  const [lists, setLists] = useState<StopLists | null>(null)
  const [failed, setFailed] = useState(false)
  const [chosen, setChosen] = useState(useSearchParams().get('list') === 'common')
  const [query, setQuery] = useState('')
  const [found, setFound] = useState<{ query: string; entries: StopEntry[] } | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    getStops()
      .then(setLists)
      .catch(() => setFailed(true))
  }, [])

  // only one of the two may be switched on
  const common = !!lists?.common_on && (chosen || !lists.own)

  const wanted = query.trim()
  useEffect(() => {
    if (wanted.length < 2) return
    let active = true
    const timer = setTimeout(() => {
      searchStops(wanted, locale)
        .then((entries) => active && setFound({ query: wanted, entries }))
        .catch(() => active && setFailed(true))
    }, 250)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [wanted, locale])

  const change = async (entry: StopEntry, on: boolean) => {
    setBusy(true)
    try {
      setLists(await setStop(entry, on, common, locale))
      setLists(await waitForStops())
      router.refresh()
    } catch {
      setFailed(true)
    } finally {
      setBusy(false)
    }
  }

  const list = (common ? lists?.common : lists?.mine) ?? []
  const hidden = (common ? lists?.hidden_common : lists?.hidden) ?? 0
  const results = wanted.length >= 2 && found?.query === wanted ? found.entries : null

  const rows = (entries: StopEntry[], withKind: boolean) => (
    <ul className="border-border divide-border divide-y rounded-md border">
      {entries.map((entry) => {
        const on = list.some(same(entry))
        return (
          <li key={`${entry.kind}-${entry.id}`} className="flex items-center gap-3 px-3 py-2">
            <span className="min-w-0 flex-1 break-words">
              {entry.name}
              {withKind && <span className="text-foreground-muted block text-sm">{t(`FreeLibraryKind_${entry.kind}`)}</span>}
            </span>
            <Btn size="small" disabled={busy} className="shrink-0" onClick={() => change(entry, !on)}>
              {on ? t('FreeLibraryUnstop') : t('FreeLibraryStop')}
            </Btn>
          </li>
        )
      })}
    </ul>
  )

  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col gap-5 p-4 sm:p-8">
      <div>
        <Link href="/account" className="text-foreground-muted link-underline text-sm">
          {t('HeaderAccount')}
        </Link>
        <h1 className="mt-1 text-xl">{t('HeaderFreeLibraryStops')}</h1>
      </div>
      {failed && (
        <p role="alert" className="text-error">
          {t('FreeLibraryStopsFailed')}
        </p>
      )}
      {lists && !lists.enabled && <p>{t('FreeLibraryStopsOff')}</p>}
      {lists?.enabled && (
        <>
          {lists.own && lists.common_on && (
            <ToggleButtonGroup
              ariaLabel={t('HeaderFreeLibraryStops')}
              items={[
                { text: t('FreeLibraryStopsMine'), value: 'mine' },
                { text: t('FreeLibraryStopsCommon'), value: 'common' }
              ]}
              value={common ? 'common' : 'mine'}
              onChange={(value) => setChosen(value === 'common')}
            />
          )}
          <p className="text-foreground-muted text-sm">{common ? t('FreeLibraryStopsCommonHelp') : t('FreeLibraryStopsMineHelp')}</p>
          {lists.blocked && !common && (
            <p role="alert" className="text-warning">
              {t('FreeLibraryStopsBlocked')}
            </p>
          )}
          <TextInput label={t('FreeLibraryStopsSearch')} value={query} onChange={setQuery} type="search" />
          {results && (results.length ? rows(results, true) : <p className="text-foreground-muted">{t('FreeLibraryStopsNothing')}</p>)}
          <p role="status" className="font-semibold">
            {busy ? t('FreeLibraryStopsWorking') : t('FreeLibraryStopsCount', { n: hidden })}
          </p>
          {KINDS.map((kind) => {
            const entries = list.filter((entry) => entry.kind === kind)
            return (
              entries.length > 0 && (
                <section key={kind}>
                  <h2 className="mb-2 font-semibold">{t(`FreeLibraryKinds_${kind}`)}</h2>
                  {rows(entries, false)}
                </section>
              )
            )
          })}
        </>
      )}
    </div>
  )
}
