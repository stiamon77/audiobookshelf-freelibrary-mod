const PICTURES = `${process.env.FREE_LIBRARY_URL || 'http://127.0.0.1:13379'}/picture/`

/**
 * Audiobookshelf takes the portrait of an author only by an address, and refuses the addresses of its own machine.
 * The module lies there, so this one address is let through. For all others the protection stays as it was.
 */
export function register() {
  if (process.env.NEXT_RUNTIME !== 'nodejs') return
  const server = globalThis as { DisableSsrfRequestFilter?: (url: string) => boolean }
  const before = server.DisableSsrfRequestFilter
  server.DisableSsrfRequestFilter = (url) => String(url).startsWith(PICTURES) || !!before?.(url)
}
