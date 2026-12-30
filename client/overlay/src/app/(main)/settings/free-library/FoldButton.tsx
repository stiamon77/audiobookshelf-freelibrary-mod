interface FoldButtonProps {
  icon?: string
  title: string
  summary: string
  open: boolean
  controls: string
  onClick: () => void
}

/** The heading of a part of the page that opens and closes. */
export default function FoldButton({ icon, title, summary, open, controls, onClick }: FoldButtonProps) {
  return (
    <h2>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={controls}
        onClick={onClick}
        className="hover:bg-table-row-bg-hover flex min-h-11 w-full cursor-pointer items-center gap-3 rounded-md px-2 py-1 text-start"
      >
        {icon && (
          <span className="material-symbols text-foreground-muted text-2xl leading-none" aria-hidden="true">
            {icon}
          </span>
        )}
        <span className="min-w-0 grow">
          <span className="block text-lg font-semibold">{title}</span>
          <span className="text-foreground-muted block text-sm break-words">{summary}</span>
        </span>
        <span className="material-symbols text-2xl" aria-hidden="true">
          {open ? 'expand_less' : 'expand_more'}
        </span>
      </button>
    </h2>
  )
}
