/** A round tick with its text, as in the menus of the module. */
export default function Tick({ text, checked, onChange }: { text: string; checked: boolean; onChange: () => void }) {
  return (
    <label className="hover:bg-foreground/5 text-foreground flex cursor-pointer items-center gap-2 px-2 py-1.5 pointer-coarse:py-2.5">
      <input type="checkbox" checked={checked} onChange={onChange} className="peer sr-only" />
      <span
        aria-hidden="true"
        className="border-foreground-muted peer-checked:border-success peer-focus-visible:outline-foreground flex h-4 w-4 shrink-0 items-center justify-center rounded-full border peer-focus-visible:outline-1 peer-focus-visible:outline-offset-2 peer-checked:[&>span]:scale-100"
      >
        <span className="bg-success h-2 w-2 scale-0 rounded-full" />
      </span>
      {text}
    </label>
  )
}
