import Btn from '@/components/ui/Btn'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useEffect, useRef, useState } from 'react'
import FreeLibraryStopForm, { packStops, type StopChoice } from './FreeLibraryStopForm'
import Tick from './Tick'

type Data = Record<string, string>

/** One of the two lists; the data of a menu item is text. on: '1' when the recording is the main one there. */
interface MainChoice {
  text: string
  data: { kind: 'main'; common: string; on: string }
}

interface FreeLibraryMenuFormProps {
  choices: unknown
  focus: boolean
  onApply: (data: Data) => void
  onEscape: () => void
}

/** What opens beside an item of the module in a menu: ticks and one button for all of them. */
export default function FreeLibraryMenuForm({ choices, focus, onApply, onEscape }: FreeLibraryMenuFormProps) {
  if ((choices as MainChoice[])[0]?.data?.kind === 'main') {
    return <MainForm choices={choices as MainChoice[]} focus={focus} onApply={onApply} onEscape={onEscape} />
  }
  return <FreeLibraryStopForm choices={choices as StopChoice[]} focus={focus} onApply={(pick) => onApply(packStops(pick))} onEscape={onEscape} />
}

/** For whom this recording is the main one of its book. */
function MainForm({ choices, focus, onApply, onEscape }: Omit<FreeLibraryMenuFormProps, 'choices'> & { choices: MainChoice[] }) {
  const t = useTypeSafeTranslations()
  const [ticks, setTicks] = useState(() => choices.map(({ data }) => !!data.on))
  const changed = choices.map(({ data }, i) => ticks[i] !== !!data.on)
  const form = useRef<HTMLFormElement>(null)
  useEffect(() => {
    if (focus) form.current?.querySelector('input')?.focus()
  }, [focus])
  return (
    <form
      ref={form}
      className="flex w-52 flex-col pt-1 text-xs"
      onSubmit={(event) => {
        event.preventDefault()
        event.stopPropagation()
        // only what was changed: '1' on, '0' off
        onApply(Object.fromEntries(choices.flatMap(({ data }, i) => (changed[i] ? [[data.common ? 'common' : 'mine', ticks[i] ? '1' : '0']] : []))))
      }}
      onKeyDown={(event) => {
        if (event.key !== 'Escape') return
        event.preventDefault()
        event.stopPropagation()
        onEscape()
      }}
    >
      {choices.map(({ text }, i) => (
        <Tick key={i} text={text} checked={ticks[i]} onChange={() => setTicks((before) => before.map((on, n) => (n === i ? !on : on)))} />
      ))}
      <p className="text-foreground-muted px-2 pb-2 text-start whitespace-normal">{t('FreeLibraryMainKeepsOwn')}</p>
      <div className="border-border border-t p-2">
        <Btn type="submit" size="small" color="bg-success" disabled={!changed.some(Boolean)} className="min-h-8 w-full justify-center text-xs">
          {t('FreeLibraryApply')}
        </Btn>
      </div>
    </form>
  )
}
