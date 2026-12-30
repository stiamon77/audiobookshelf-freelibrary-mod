'use client'

import Btn from '@/components/ui/Btn'
import { useClickOutside } from '@/hooks/useClickOutside'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { autoUpdate, flip, offset, shift, useFloating } from '@floating-ui/react-dom'
import { type RefObject, useCallback, useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { HideKind } from './api'

/** One thing to tick. The lists of a menu carry it as the data of their items, so all the values are text. */
export interface StopChoice {
  text: string
  /** common: '1' for the list of all listeners, '' for one's own */
  data?: { kind: string; common: string }
}

/** What to put on which list */
export interface StopPick {
  mine: HideKind[]
  common: HideKind[]
}

interface StopChoicesProps {
  /** which of the two lists this person may use */
  own: boolean
  forAll: boolean
  count: number
  /** names, when it is one book; null when it has no author */
  author?: string | null
  /** the same for the narrators */
  narrator?: string | null
  genres: [number, string][]
}

const short = (name?: string | null) => (name && name.length > 40 ? `${name.slice(0, 39)}…` : name)

/** The same choices wherever books are put on a stop list: first one's own list, then the common one. */
export function useStopChoices() {
  const t = useTypeSafeTranslations()
  return useCallback(
    ({ own, forAll, count, author, narrator, genres }: StopChoicesProps) => {
      const texts: [HideKind, string][] = []
      const writer = short(author)
      if (writer) texts.push(['author', t(writer.includes(',') ? 'FreeLibraryAuthorsNamed' : 'FreeLibraryAuthorNamed', { name: writer })])
      else if (author === undefined) texts.push(['author', t('FreeLibraryAuthor', { count })])
      texts.push(['book', t('FreeLibraryBook', { count })])
      const reader = short(narrator)
      if (reader) texts.push(['narrator', t(reader.includes(',') ? 'FreeLibraryNarratorsNamed' : 'FreeLibraryNarratorNamed', { name: reader })])
      else if (narrator === undefined) texts.push(['narrator', t('FreeLibraryNarrator', { count })])
      for (const [id, name] of genres) texts.push([`genre:${id}`, t('FreeLibraryGenreNamed', { name })])
      return [...(own ? [''] : []), ...(forAll ? ['1'] : [])].flatMap((common) => texts.map(([kind, text]) => ({ text, data: { kind, common } })))
    },
    [t]
  )
}

/** A menu hands the ticks over as text */
export const packStops = ({ mine, common }: StopPick) => ({ mine: mine.join(), common: common.join() })
export const unpackStops = (data?: Record<string, string>): StopPick => {
  const kinds = (text?: string) => (text ? (text.split(',') as HideKind[]) : [])
  return { mine: kinds(data?.mine), common: kinds(data?.common) }
}

interface FreeLibraryStopFormProps {
  choices: StopChoice[]
  busy?: boolean
  /** opened with the keyboard: go to the first box */
  focus?: boolean
  onApply: (lists: StopPick) => void
  onEscape?: () => void
}

/** From whom to hide and what, with one button for all of it. Stands in the menus and in the window of a button. */
export default function FreeLibraryStopForm({ choices, busy = false, focus = false, onApply, onEscape }: FreeLibraryStopFormProps) {
  const t = useTypeSafeTranslations()
  const id = useId()
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set())
  const form = useRef<HTMLFormElement>(null)
  useEffect(() => {
    if (focus) form.current?.querySelector('input')?.focus()
  }, [focus])

  const key = ({ data }: StopChoice) => `${data?.common}-${data?.kind}`
  const toggle = (choice: StopChoice) =>
    setTicked((before) => {
      const next = new Set(before)
      if (!next.delete(key(choice))) next.add(key(choice))
      return next
    })
  const chosen = (common: string) =>
    choices.filter((choice) => choice.data?.common === common && ticked.has(key(choice))).map(({ data }) => data?.kind as HideKind)

  return (
    <form
      ref={form}
      className="flex min-w-40 flex-col pt-1 text-xs"
      onSubmit={(event) => {
        event.preventDefault()
        event.stopPropagation()
        onApply({ mine: chosen(''), common: chosen('1') })
      }}
      onKeyDown={(event) => {
        if (event.key !== 'Escape' || !onEscape) return
        event.preventDefault()
        event.stopPropagation()
        onEscape()
      }}
    >
      {/* a book may have many genres: the lists scroll, the button stays in sight */}
      <div className="max-h-[min(28rem,calc(100dvh-10rem))] overflow-y-auto">
        {['', '1'].map((common) => {
          const group = choices.filter((choice) => choice.data?.common === common)
          if (!group.length) return null
          return (
            <div key={common} role="group" aria-labelledby={`${id}-${common}`} className="pb-1">
              <p id={`${id}-${common}`} className="text-foreground-muted px-2 py-1 font-semibold">
                {t(common ? 'FreeLibraryFromAll' : 'FreeLibraryFromMe')}
              </p>
              {group.map((choice) => (
                <label
                  key={key(choice)}
                  className="hover:bg-foreground/5 text-foreground flex cursor-pointer items-center gap-2 px-2 py-1.5 pointer-coarse:py-2.5"
                >
                  <input type="checkbox" checked={ticked.has(key(choice))} onChange={() => toggle(choice)} className="peer sr-only" />
                  <span
                    aria-hidden="true"
                    className="border-foreground-muted peer-checked:border-success peer-focus-visible:outline-foreground flex h-4 w-4 shrink-0 items-center justify-center rounded-full border peer-focus-visible:outline-1 peer-focus-visible:outline-offset-2 peer-checked:[&>span]:scale-100"
                  >
                    <span className="bg-success h-2 w-2 scale-0 rounded-full" />
                  </span>
                  {choice.text}
                </label>
              ))}
            </div>
          )
        })}
      </div>
      <div className="border-border border-t p-2">
        <Btn type="submit" size="small" color="bg-success" disabled={busy || !ticked.size} loading={busy} className="min-h-8 w-full justify-center text-xs">
          {t('FreeLibraryApply')}
        </Btn>
      </div>
    </form>
  )
}

interface StopPopoverProps {
  choices: StopChoice[]
  busy: boolean
  anchor: RefObject<HTMLButtonElement | null>
  /** resolves to true when it worked, then the window closes */
  onApply: (lists: StopPick) => Promise<boolean>
  onClose: () => void
}

/** The same form in a window of its own, under a button. */
export function StopPopover({ choices, busy, anchor, onApply, onClose }: StopPopoverProps) {
  const t = useTypeSafeTranslations()
  const ref = useRef<HTMLDivElement>(null)
  const { refs, floatingStyles } = useFloating({
    placement: 'bottom',
    strategy: 'fixed',
    elements: { reference: anchor.current },
    // on a low screen above the button, and if it does not fit there either, over it: Apply has to stay in sight
    middleware: [offset(4), flip({ padding: 8 }), shift({ padding: 8, crossAxis: true })],
    whileElementsMounted: autoUpdate
  })
  useClickOutside(ref, anchor, onClose, true)
  useEffect(() => {
    const button = anchor.current
    return () => button?.focus()
  }, [anchor])

  return createPortal(
    <div
      ref={(node) => {
        ref.current = node
        refs.setFloating(node)
      }}
      style={floatingStyles}
      role="dialog"
      aria-label={t('FreeLibraryAddToStopList')}
      className="bg-bg border-black-200 z-80 rounded-md border whitespace-nowrap shadow-lg"
    >
      <FreeLibraryStopForm choices={choices} busy={busy} focus onApply={(lists) => void onApply(lists).then((done) => done && onClose())} onEscape={onClose} />
    </div>,
    document.body
  )
}
