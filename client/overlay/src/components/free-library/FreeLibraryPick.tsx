'use client'

import { useLibrary } from '@/contexts/LibraryContext'
import Btn from '@/components/ui/Btn'
import { useMediaQuery } from '@/hooks/useMediaQuery'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import type { TranslationKey } from '@/types/translations'
import { useLocale } from 'next-intl'
import { type ReactNode, useEffect, useId, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useFreeLibrary } from './activity'
import { getPickCounts } from './api'
import {
  countPicked,
  HAS,
  LENGTHS,
  MINE,
  type Named,
  NOTHING,
  type Pick,
  type PickCounts,
  pickParam,
  RATINGS,
  setPick,
  setPickOpen,
  toggle,
  toggleNamed,
  usePick,
  usePickOpen
} from './pick'

const BUTTON = 'freeLibraryPickButton'

/** Everything that is chosen, in words, each with a way to take it back */
function useChosen(pick: Pick): { key: string; text: string; less: Pick }[] {
  const t = useTypeSafeTranslations()
  return [
    ...LENGTHS.filter((v) => pick.len.includes(v)).map((v) => ({ key: `len-${v}`, text: t(`FreeLibraryPickLen_${v}`), less: toggle(pick, 'len', v) })),
    ...HAS.filter((v) => pick.has.includes(v)).map((v) => ({ key: `has-${v}`, text: t(`FreeLibraryPickChip_${v}`), less: toggle(pick, 'has', v) })),
    ...pick.voice.map((v) => ({ key: `voice-${v.id}`, text: t('FreeLibraryPickVoiceOf', { name: v.name }), less: toggleNamed(pick, 'voice', v) })),
    ...pick.genre.map((v) => ({ key: `genre-${v.id}`, text: v.name, less: toggleNamed(pick, 'genre', v) })),
    ...MINE.filter((v) => pick.mine.includes(v)).map((v) => ({ key: `mine-${v}`, text: t(`FreeLibraryPickMine_${v}`), less: toggle(pick, 'mine', v) })),
    ...(pick.rating ? [{ key: 'rating', text: t('FreeLibraryPickRatingOf', { n: pick.rating }), less: { ...pick, rating: null } }] : [])
  ]
}

/** In the toolbar, before the stock filter */
export function FreeLibraryPickButton() {
  const t = useTypeSafeTranslations()
  const { library } = useLibrary()
  const ours = useFreeLibrary(library.id)
  const pick = usePick(library.id)
  const open = usePickOpen()
  const n = countPicked(pick)
  if (!ours?.pick && !n) return null
  return (
    <button
      type="button"
      id={BUTTON}
      aria-expanded={open}
      aria-label={n ? t('FreeLibraryPickChosen', { n }) : t('FreeLibraryPick')}
      onClick={() => setPickOpen(!open)}
      className={mergeClasses(
        'bg-primary hover:bg-primary-hover flex h-9 shrink-0 cursor-pointer items-center gap-1.5 rounded-md border px-2 text-sm md:px-3',
        n || open ? 'border-warning' : 'border-border'
      )}
    >
      <span className="material-symbols text-xl" aria-hidden="true">
        tune
      </span>
      <span className="hidden md:inline">{t('FreeLibraryPick')}</span>
      {n > 0 && (
        <span
          aria-hidden="true"
          className="bg-warning flex h-5 min-w-5 items-center justify-center rounded-full px-1 text-xs font-bold text-black tabular-nums"
        >
          {n}
        </span>
      )}
    </button>
  )
}

/** Around the shelf: what is chosen above it, the panel beside it. On a small screen the panel takes all of it. */
export function FreeLibraryPickShelf({ on, children }: { on: boolean; children: ReactNode }) {
  const t = useTypeSafeTranslations()
  const { library } = useLibrary()
  const pick = usePick(library.id)
  const open = usePickOpen()
  const wide = useMediaQuery('lg')
  const ours = useFreeLibrary(library.id)
  const chosen = useChosen(pick)

  useEffect(() => () => setPickOpen(false), []) // another page

  if (!on) return children
  return (
    <div className="flex h-full min-w-0">
      <div className="flex min-w-0 flex-1 flex-col">
        {chosen.length > 0 && (
          <ul
            cy-id="freeLibraryPicked"
            aria-label={t('FreeLibraryPick')}
            className="flex shrink-0 items-center gap-2 overflow-x-auto px-4 pt-3 pb-1 md:flex-wrap"
          >
            {chosen.map(({ key, text, less }) => (
              <li key={key} className="shrink-0">
                <button
                  type="button"
                  aria-label={t('FreeLibraryPickRemove', { name: text })}
                  onClick={() => setPick(library.id, less)}
                  className="border-warning bg-warning/15 hover:bg-warning/25 flex h-9 cursor-pointer items-center gap-1.5 rounded-full border ps-3 pe-2 text-sm whitespace-nowrap"
                >
                  {text}
                  <span className="material-symbols text-lg leading-none" aria-hidden="true">
                    close
                  </span>
                </button>
              </li>
            ))}
            <li className="shrink-0">
              <button
                type="button"
                onClick={() => setPick(library.id, NOTHING)}
                className="text-foreground-muted hover:text-foreground h-9 cursor-pointer px-2 text-sm whitespace-nowrap underline"
              >
                {t('FreeLibraryPickResetAll')}
              </button>
            </li>
          </ul>
        )}
        <div className="min-h-0 flex-1">{children}</div>
      </div>
      {open &&
        ours?.pick &&
        (wide ? (
          <PickPanel key={library.id} libraryId={library.id} />
        ) : (
          createPortal(<PickPanel key={library.id} libraryId={library.id} small />, document.body)
        ))}
    </div>
  )
}

/** In place of the shelf when nothing fits */
export function FreeLibraryPickNothing() {
  const t = useTypeSafeTranslations()
  const { library, filterBy, updateSetting } = useLibrary()
  return (
    <section className="flex flex-col items-center gap-3 px-4 py-16 text-center">
      <h2 className="text-xl font-semibold">{t('FreeLibraryPickNothing')}</h2>
      <p className="text-foreground-muted max-w-md">{t(filterBy === 'all' ? 'FreeLibraryPickNothingHelp' : 'FreeLibraryPickNothingFilter')}</p>
      <Btn
        color="bg-success"
        onClick={() => {
          setPick(library.id, NOTHING)
          if (filterBy !== 'all') updateSetting('filterBy', 'all')
        }}
      >
        {t('FreeLibraryPickResetAll')}
      </Btn>
    </section>
  )
}

/** Is the shelf narrowed by the panel? Then an empty one is not an empty library. */
export const useIsPicked = () => countPicked(usePick(useLibrary().library?.id)) > 0

function PickPanel({ libraryId, small }: { libraryId: string; small?: boolean }) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()
  const titleId = useId()
  const { filterBy } = useLibrary()
  const pick = usePick(libraryId)
  const [counts, setCounts] = useState<PickCounts | null>(null)
  const [failed, setFailed] = useState(false)
  const [find, setFind] = useState({ voice: '', genre: '' })
  const closeRef = useRef<HTMLButtonElement>(null)
  const panelRef = useRef<HTMLElement>(null)
  const param = pickParam(pick)

  const path = useMemo(() => {
    const params = new URLSearchParams()
    if (filterBy && filterBy !== 'all') params.set('filter', filterBy)
    if (param) params.set('pick', param)
    return `/api/libraries/${libraryId}/items?${params}`
  }, [filterBy, libraryId, param])

  useEffect(() => {
    let current = true
    const timer = setTimeout(
      () =>
        getPickCounts(path, find, locale)
          .then((next) => {
            if (!current) return
            setCounts(next)
            setFailed(false)
          })
          .catch(() => current && setFailed(true)),
      find.voice || find.genre ? 250 : 0
    )
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [find, locale, path])

  const close = () => {
    setPickOpen(false)
    document.getElementById(BUTTON)?.focus()
  }

  useEffect(() => {
    closeRef.current?.focus()
    const key = (event: KeyboardEvent) => {
      if (small && event.key === 'Tab') {
        const stops = [...(panelRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input') ?? [])]
        const edge = event.shiftKey ? stops[0] : stops[stops.length - 1]
        if (document.activeElement !== edge && panelRef.current?.contains(document.activeElement)) return
        event.preventDefault()
        ;(event.shiftKey ? stops[stops.length - 1] : stops[0])?.focus()
        return
      }
      if (event.key !== 'Escape' || event.defaultPrevented) return
      setPickOpen(false)
      document.getElementById(BUTTON)?.focus()
    }
    document.addEventListener('keydown', key)
    return () => document.removeEventListener('keydown', key)
  }, [small])

  const set = (next: Pick) => setPick(libraryId, next)

  const section = (title: TranslationKey, children: ReactNode) => (
    <section aria-label={t(title)} className="border-border border-t py-3.5">
      <h3 className="mb-2.5 font-semibold">{t(title)}</h3>
      <div className="flex flex-wrap gap-2">{children}</div>
    </section>
  )
  /** A kind with names to look for */
  const named = (kind: 'voice' | 'genre', title: TranslationKey, label: TranslationKey) => {
    const rows: (Named & { n?: number })[] = counts ? [...pick[kind].filter(({ id }) => !counts[kind].some((x) => x.id === id)), ...counts[kind]] : pick[kind]
    return section(
      title,
      <>
        <label className="border-border bg-primary focus-within:border-foreground-muted flex h-11 w-full items-center gap-2 rounded-md border px-2.5">
          <span className="material-symbols text-foreground-muted text-xl" aria-hidden="true">
            search
          </span>
          <span className="sr-only">{t(label)}</span>
          <input
            type="search"
            value={find[kind]}
            placeholder={t(label)}
            onChange={(event) => setFind({ ...find, [kind]: event.target.value })}
            onKeyDown={(event) => {
              if (event.key !== 'Escape' || !find[kind]) return
              event.preventDefault()
              event.nativeEvent.stopImmediatePropagation()
              setFind({ ...find, [kind]: '' })
            }}
            className="min-w-0 flex-1 bg-transparent outline-none"
          />
        </label>
        {rows.map((x) => (
          <Condition key={x.id} on={pick[kind].some(({ id }) => id === x.id)} n={x.n} onClick={() => set(toggleNamed(pick, kind, x))}>
            {x.name}
          </Condition>
        ))}
        {counts && find[kind].trim() && !counts[kind].some((x) => !x.on) && (
          <p className="text-foreground-muted w-full text-sm">{t('FreeLibraryPickNotFound')}</p>
        )}
      </>
    )
  }

  return (
    <aside
      ref={panelRef}
      cy-id="freeLibraryPickPanel"
      role={small ? 'dialog' : undefined}
      aria-modal={small}
      aria-labelledby={titleId}
      className={mergeClasses('bg-bg flex flex-col', small ? 'fixed inset-0 z-[70]' : 'border-border h-full w-[25rem] shrink-0 border-s shadow-lg')}
    >
      <div className="flex shrink-0 items-center justify-between gap-3 px-5 pt-3 pb-2">
        <h2 id={titleId} className="text-xl font-semibold">
          {t('FreeLibraryPickTitle')}
        </h2>
        <div className="flex items-center gap-1">
          {countPicked(pick) > 0 && (
            <button
              type="button"
              onClick={() => set(NOTHING)}
              className="text-foreground-muted hover:text-foreground h-11 cursor-pointer px-2 text-sm underline"
            >
              {t('FreeLibraryPickReset')}
            </button>
          )}
          <button
            ref={closeRef}
            type="button"
            aria-label={t('FreeLibraryPickClose')}
            onClick={close}
            className="flex size-11 cursor-pointer items-center justify-center"
          >
            <span className="material-symbols text-2xl" aria-hidden="true">
              close
            </span>
          </button>
        </div>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-20 max-lg:pb-6">
        {failed && (
          <p role="alert" className="text-error pb-3">
            {t('FreeLibraryPickFailed')}
          </p>
        )}
        {section(
          'FreeLibraryPickLength',
          LENGTHS.map((v) => (
            <Condition key={v} on={pick.len.includes(v)} n={counts?.len[v]} onClick={() => set(toggle(pick, 'len', v))}>
              {t(`FreeLibraryPickLen_${v}`)}
            </Condition>
          ))
        )}
        {section(
          'FreeLibraryPickHas',
          HAS.map((v) => (
            <Condition key={v} on={pick.has.includes(v)} n={counts?.has[v]} onClick={() => set(toggle(pick, 'has', v))}>
              {t(`FreeLibraryPickHas_${v}`)}
            </Condition>
          ))
        )}
        {named('voice', 'FreeLibraryPickVoice', 'FreeLibraryPickFindVoice')}
        {named('genre', 'FreeLibraryPickGenre', 'FreeLibraryPickFindGenre')}
        {section(
          'FreeLibraryPickMine',
          MINE.map((v) => (
            <Condition key={v} on={pick.mine.includes(v)} n={counts?.mine[v]} onClick={() => set(toggle(pick, 'mine', v))}>
              {t(`FreeLibraryPickMine_${v}`)}
            </Condition>
          ))
        )}
        {(counts?.rating || pick.rating) &&
          section(
            'FreeLibraryPickRating',
            RATINGS.map((v) => (
              <Condition key={v} on={pick.rating === v} n={counts?.rating?.[v]} onClick={() => set({ ...pick, rating: pick.rating === v ? null : v })}>
                {t('FreeLibraryPickFrom', { n: v })}
              </Condition>
            ))
          )}
      </div>
      {small && (
        <div className="bg-primary shrink-0 p-4 shadow-[0_-4px_12px_rgba(0,0,0,0.35)]" style={{ paddingBottom: 'max(1rem, env(safe-area-inset-bottom))' }}>
          <Btn color="bg-success" className="h-12 w-full text-base" onClick={close}>
            {counts ? t('FreeLibraryPickShow', { count: counts.total }) : t('FreeLibraryPickShowAny')}
          </Btn>
        </div>
      )}
    </aside>
  )
}

/** A condition with the number of books it would leave. One that leaves none cannot be pressed, but can be taken back. */
function Condition({ on, n, onClick, children }: { on: boolean; n?: number; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      disabled={n === 0 && !on}
      onClick={onClick}
      className={mergeClasses(
        'flex min-h-11 max-w-full cursor-pointer items-center gap-1.5 rounded-full border px-3.5 text-start text-[0.95rem] disabled:cursor-default disabled:opacity-40 lg:min-h-9',
        on ? 'border-warning bg-warning/15' : 'border-border bg-primary/40 enabled:hover:bg-primary'
      )}
    >
      {on && (
        <span className="material-symbols text-warning text-lg leading-none" aria-hidden="true">
          check
        </span>
      )}
      <span className="min-w-0 break-words">{children}</span>
      {n !== undefined && <span className="text-foreground-muted text-sm tabular-nums">{n}</span>}
    </button>
  )
}
