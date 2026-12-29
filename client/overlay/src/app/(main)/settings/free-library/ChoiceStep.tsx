'use client'

import Btn from '@/components/ui/Btn'
import Checkbox from '@/components/ui/Checkbox'
import TextInput from '@/components/ui/TextInput'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import { useLocale } from 'next-intl'
import { useMemo, useState } from 'react'
import type { CatalogBook, Choice, FreeLibraryCatalog } from './freeLibraryApi'

/** Longer lists are cut; the search field narrows them down. */
const MAX_ROWS = 300

interface Row {
  id: number
  label: string
  note?: string
  count?: number
}

interface ColumnProps {
  title: string
  rows: Row[]
  isOn: (id: number) => boolean
  onChange: (ids: number[], on: boolean) => void
  emptyText: string
}

function Column({ title, rows, isOn, onChange, emptyText }: ColumnProps) {
  const t = useTypeSafeTranslations()
  const [search, setSearch] = useState('')

  const found = useMemo(() => {
    const needle = search.trim().toLowerCase()
    return needle ? rows.filter((row) => `${row.label} ${row.note ?? ''}`.toLowerCase().includes(needle)) : rows
  }, [rows, search])
  const ids = found.map((row) => row.id)

  return (
    <section aria-label={title} className="border-border bg-bg flex min-w-0 flex-col rounded-md border">
      <div className="border-border flex flex-col gap-2 border-b p-2">
        <h3 className="flex justify-between gap-2 font-semibold">
          <span>{title}</span>
          <span className="text-foreground-muted font-normal">
            {t('FreeLibraryCountOf', { n: rows.filter((row) => isOn(row.id)).length, total: rows.length })}
          </span>
        </h3>
        <div className="flex flex-wrap gap-1">
          <Btn size="small" className="grow px-2" onClick={() => onChange(ids, true)} disabled={!ids.length}>
            {t('FreeLibrarySelectAll')}
          </Btn>
          <Btn size="small" className="grow px-2" onClick={() => onChange(ids, false)} disabled={!ids.length}>
            {t('FreeLibrarySelectNone')}
          </Btn>
        </div>
        <TextInput
          value={search}
          onChange={setSearch}
          placeholder={t('FreeLibraryFind')}
          ariaLabel={`${t('FreeLibraryFind')}: ${title}`}
          clearable
          size="small"
        />
      </div>
      <div className="h-80 overflow-y-auto p-1">
        {found.slice(0, MAX_ROWS).map((row) => (
          <label key={row.id} className="hover:bg-table-row-bg-hover flex min-h-10 cursor-pointer items-center gap-1 rounded-sm py-1">
            <Checkbox value={isOn(row.id)} onChange={(on) => onChange([row.id], on)} size="small" className="shrink-0" ariaLabel={row.label} />
            <span className="min-w-0 grow text-sm break-words">
              {row.label}
              {row.note && <span className="text-foreground-muted block text-xs">{row.note}</span>}
            </span>
            {row.count !== undefined && <span className="text-foreground-muted px-1 text-sm">{row.count}</span>}
          </label>
        ))}
        {found.length > MAX_ROWS && <p className="text-foreground-muted p-2 text-sm">{t('FreeLibraryShownFirst', { n: MAX_ROWS, total: found.length })}</p>}
        {!found.length && <p className="text-foreground-muted p-2 text-sm">{search ? t('MessageNoResults') : emptyText}</p>}
      </div>
    </section>
  )
}

const toggled = <T,>(list: T[], ids: T[], on: boolean): T[] => {
  const set = new Set(list)
  ids.forEach((id) => (on ? set.add(id) : set.delete(id)))
  return [...set]
}

const authorsOf = (book: CatalogBook, catalog: FreeLibraryCatalog) =>
  book[2]
    .slice(0, 2)
    .map((id) => catalog.authors[id])
    .join(', ') + (book[2].length > 2 ? '…' : '')

/** The same rules as Catalog.wanted() in the module. */
function useCascade(catalog: FreeLibraryCatalog, choice: Choice) {
  const t = useTypeSafeTranslations()
  const locale = useLocale()

  return useMemo(() => {
    const genres = new Set(choice.genres)
    const subs = new Set(choice.subs)
    const langs = new Set(choice.langs)
    const authorsOff = new Set(choice.authors_off)
    const collator = new Intl.Collator(locale)
    const byLabel = (a: Row, b: Row) => (a.id === 0 ? 1 : b.id === 0 ? -1 : collator.compare(a.label, b.label))
    const count = (books: CatalogBook[], idsOf: (book: CatalogBook) => number[], label: (id: number) => string): Row[] => {
      const totals = new Map<number, number>()
      books.forEach((book) => new Set(idsOf(book)).forEach((id) => totals.set(id, (totals.get(id) ?? 0) + 1)))
      return [...totals].map(([id, n]) => ({ id, label: label(id), count: n })).sort(byLabel)
    }

    const spoken = catalog.books.filter((book) => Object.keys(book[4]).some((code) => langs.has(code)))
    const genreRows = count(
      spoken,
      (book) => book[3].map(([genre]) => genre),
      (id) => (id ? catalog.genres[id] : t('FreeLibraryNoGenre'))
    )
    const inGenre = spoken.filter((book) => book[3].some(([genre]) => genres.has(genre)))
    const hasSubs = catalog.books.some((book) => book[3].some(([, sub]) => sub))
    const subRows = hasSubs
      ? count(
          inGenre,
          (book) => book[3].filter(([genre]) => genres.has(genre)).map(([, sub]) => sub),
          (id) => (id ? catalog.genres[id] : t('FreeLibraryNoSubgenre'))
        )
      : []
    const inSub = inGenre.filter((book) => book[3].some(([genre, sub]) => genres.has(genre) && subs.has(sub)))
    const authorRows = count(
      inSub,
      (book) => book[2],
      (id) => catalog.authors[id]
    )
    const byAuthor = inSub.filter((book) => !book[2].length || book[2].some((id) => !authorsOff.has(id)))
    const bookRows = byAuthor.map((book) => ({ id: book[0], label: book[1], note: authorsOf(book, catalog) })).sort(byLabel)

    return { genreRows, subRows, hasSubs, authorRows, bookRows }
  }, [catalog, choice, locale, t])
}

interface ChoiceStepProps {
  catalog: FreeLibraryCatalog
  choice: Choice
  chosen: { books: number; voices: number; megabytes: number }
  onChange: (choice: Choice) => void
  formatSize: (megabytes: number) => string
}

export default function ChoiceStep({ catalog, choice, chosen, onChange, formatSize }: ChoiceStepProps) {
  const t = useTypeSafeTranslations()
  const { books, voices, megabytes } = chosen
  const { genreRows, subRows, hasSubs, authorRows, bookRows } = useCascade(catalog, choice)

  return (
    <div className="flex flex-col gap-3">
      <div role="group" aria-label={t('FreeLibraryVoiceLanguage')} className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold">{t('FreeLibraryVoiceLanguage')}</span>
        {Object.entries(catalog.langs).map(([code, name]) => {
          const on = choice.langs.includes(code)
          return (
            <button
              key={code}
              type="button"
              aria-pressed={on}
              onClick={() => onChange({ ...choice, langs: toggled(choice.langs, [code], !on) })}
              className={mergeClasses(
                'border-border flex h-10 cursor-pointer items-center gap-1 rounded-md border px-3',
                on ? 'bg-button-selected-bg' : 'bg-primary'
              )}
            >
              <span className="material-symbols text-lg" aria-hidden="true">
                {on ? 'check' : 'add'}
              </span>
              {name}
            </button>
          )
        })}
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Column
          title={t('FreeLibraryGenres')}
          rows={genreRows}
          isOn={(id) => choice.genres.includes(id)}
          onChange={(ids, on) => onChange({ ...choice, genres: toggled(choice.genres, ids, on) })}
          emptyText={t('FreeLibraryNoVoices')}
        />
        <Column
          title={t('FreeLibrarySubgenres')}
          rows={subRows}
          isOn={(id) => choice.subs.includes(id)}
          onChange={(ids, on) => onChange({ ...choice, subs: toggled(choice.subs, ids, on) })}
          emptyText={hasSubs ? t('FreeLibraryPickGenre') : t('FreeLibraryNoSubgenresInCatalog')}
        />
        <Column
          title={t('FreeLibraryAuthors')}
          rows={authorRows}
          isOn={(id) => !choice.authors_off.includes(id)}
          onChange={(ids, on) => onChange({ ...choice, authors_off: toggled(choice.authors_off, ids, !on) })}
          emptyText={t('FreeLibraryPickSubgenre')}
        />
        <Column
          title={t('FreeLibraryBooks')}
          rows={bookRows}
          isOn={(id) => !choice.books_off.includes(id)}
          onChange={(ids, on) => onChange({ ...choice, books_off: toggled(choice.books_off, ids, !on) })}
          emptyText={t('FreeLibraryPickAuthor')}
        />
      </div>
      <p role="status">
        <strong className="text-lg font-semibold">
          {books ? t('FreeLibraryChosen', { books, voices, size: formatSize(megabytes) }) : t('FreeLibraryChosenNothing')}
        </strong>
        <span className="text-foreground-muted block text-sm">{t('FreeLibraryChosenHelp')}</span>
      </p>
    </div>
  )
}
