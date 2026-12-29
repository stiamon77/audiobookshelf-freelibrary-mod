'use client'

import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { mergeClasses } from '@/lib/merge-classes'
import { type KeyboardEvent, type PointerEvent, useState } from 'react'
import StarIcon from './StarIcon'

interface StarsProps {
  label: string
  /** 1-10, two points a star; 0: not rated */
  value: number
  disabled?: boolean
  onRate: (value: number) => void
  /** The value under the pointer, to show it as a number; null when the pointer leaves. */
  onPreview?: (value: number | null) => void
  className?: string
}

/** Five stars with halves. A press on the present rating takes it back. */
export default function Stars({ label, value, disabled = false, onRate, onPreview, className }: StarsProps) {
  const t = useTypeSafeTranslations()
  const [preview, setValue] = useState<number | null>(null)
  const setPreview = (next: number | null) => {
    if (next === preview) return
    setValue(next)
    onPreview?.(next)
  }
  const shown = preview ?? value

  const at = (event: { currentTarget: HTMLElement; clientX: number }) => {
    const box = event.currentTarget.getBoundingClientRect()
    return Math.min(10, Math.max(1, Math.ceil(((event.clientX - box.left) / box.width) * 10)))
  }
  const handleKeyDown = (event: KeyboardEvent) => {
    const next = {
      ArrowRight: value + 1,
      ArrowUp: value + 1,
      ArrowLeft: value - 1,
      ArrowDown: value - 1,
      Home: 1,
      End: 10,
      Delete: 0,
      Backspace: 0
    }[event.key]
    if (next === undefined || disabled) return
    event.preventDefault()
    if (next >= 0 && next <= 10 && next !== value) onRate(next)
  }

  return (
    <div
      role="slider"
      tabIndex={disabled ? -1 : 0}
      dir="ltr"
      aria-label={label}
      aria-disabled={disabled}
      aria-valuemin={0}
      aria-valuemax={10}
      aria-valuenow={value}
      aria-valuetext={value ? t('FreeLibraryOfTen', { label, n: value }) : t('FreeLibraryNotRated', { label })}
      onKeyDown={handleKeyDown}
      onPointerMove={(event: PointerEvent<HTMLDivElement>) => event.pointerType === 'mouse' && !disabled && setPreview(at(event))}
      onPointerLeave={() => setPreview(null)}
      onClick={(event) => {
        if (disabled) return
        const next = at(event)
        setPreview(null)
        onRate(next === value ? 0 : next)
      }}
      className={mergeClasses('inline-flex w-max touch-manipulation rounded-md select-none', disabled ? 'cursor-default' : 'cursor-pointer', className)}
    >
      {[0, 2, 4, 6, 8].map((below) => (
        <StarIcon key={below} fill={Math.min(1, Math.max(0, (shown - below) / 2))} />
      ))}
    </div>
  )
}
