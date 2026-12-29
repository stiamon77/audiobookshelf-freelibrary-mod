import { staticPageMetadata } from '@/lib/pageMetadata'
import type { Metadata } from 'next'
import StopListClient from './StopListClient'

export async function generateMetadata(): Promise<Metadata> {
  return staticPageMetadata('TitleFreeLibraryStops')
}

export default function StopListPage() {
  return <StopListClient />
}
