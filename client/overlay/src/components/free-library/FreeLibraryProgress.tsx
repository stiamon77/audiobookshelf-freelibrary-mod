'use client'

import type { ReactNode } from 'react'
import { useItemInfo } from './itemInfo'

/** The panel "Your progress": for the books of the module the big buttons tell it, for the others it stays. */
export default function FreeLibraryProgress({ itemId, children }: { itemId: string; children: ReactNode }) {
  return useItemInfo(itemId).info ? null : children
}
