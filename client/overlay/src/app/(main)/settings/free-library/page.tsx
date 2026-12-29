import { staticPageMetadata } from '@/lib/pageMetadata'
import type { Metadata } from 'next'
import FreeLibraryClient from './FreeLibraryClient'

export async function generateMetadata(): Promise<Metadata> {
  return staticPageMetadata('TitleSettingsFreeLibrary')
}

export default function FreeLibraryPage() {
  return <FreeLibraryClient />
}
