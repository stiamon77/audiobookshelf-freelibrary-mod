import type { AppBarNavMenuItemConfig } from '@/app/(main)/appBarNavMenuItems'
import { useTypeSafeTranslations } from '@/hooks/useTypeSafeTranslations'
import { useCallback, useEffect, useState } from 'react'
import { getStops } from './api'

/** "Stop lists" in the menu of the user, above "Logout"; not there when the administrator has switched them off. */
export function useStopListItem() {
  const t = useTypeSafeTranslations()
  const [enabled, setEnabled] = useState(false)
  useEffect(() => {
    getStops()
      .then((lists) => setEnabled(lists.enabled))
      .catch(() => {})
  }, [])

  return useCallback(
    (items: AppBarNavMenuItemConfig[]) => {
      if (!enabled) return items
      const label = t('HeaderFreeLibraryStops')
      const own: AppBarNavMenuItemConfig = {
        id: 'free-library-stops',
        type: 'link',
        href: '/account/free-library',
        label,
        ariaLabel: label,
        icon: 'visibility_off'
      }
      const end = items.findIndex((item) => item.type === 'logout')
      return [...items.slice(0, end), own, ...items.slice(end)]
    },
    [enabled, t]
  )
}
