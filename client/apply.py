#!/usr/bin/env python3
"""Put the Free Library page into a checkout of audiobookshelf-client-react.

Stops with an error if the client changed so much that a place to insert was not found."""
import json
import pathlib
import shutil
import sys

here, client = pathlib.Path(__file__).resolve().parent, pathlib.Path(sys.argv[1])
shutil.copytree(here / 'overlay', client, dirs_exist_ok=True)


def insert(file, *changes):
    """changes: (text that must occur exactly once, what to put after it[, 'instead'])"""
    path = client / 'src' / file
    text = path.read_text(encoding='utf-8')
    if 'ree-library' in text or 'FreeLibrary' in text:
        return
    for old, new, *instead in changes:
        if text.count(old) != 1:
            sys.exit(f'{file} changed, not found: {old.strip()}')
        text = text.replace(old, new if instead else old + new)
    path.write_text(text, encoding='utf-8')


insert('app/(main)/settings/settingsNavItems.ts',
       ("    | 'HeaderAuthentication'\n", "    | 'HeaderFreeLibrary'\n"),
       ('  href: string\n  moreInfoUrl?: string\n}\n\nexport const SETTINGS_MORE', '  href: string\n  icon?: string\n  moreInfoUrl?: string\n}\n\nexport const SETTINGS_MORE', 'instead'),
       ("href: '/settings/authentication' }", ",\n  { messageKey: 'HeaderFreeLibrary', href: '/settings/free-library', icon: 'free-library' }"))
# only our item has an icon, so it can be told from the stock ones
ICON = '<FreeLibraryIcon />'
ICON_IMPORT = ("'use client'\n\n", "import FreeLibraryIcon from '@/components/free-library/FreeLibraryIcon'\n")
# the stock list of settings left room for one line under it, a second one fell off the screen
insert('app/(main)/settings/SideNavContent.tsx', ICON_IMPORT,
       ('    <>\n      <nav className="h-full max-h-[calc(100%-2rem)] w-full', '    <div className="flex h-full flex-col">\n      <nav className="min-h-0 w-full flex-1', 'instead'),
       ('      </div>\n    </>\n', '      </div>\n    </div>\n', 'instead'),
       ('        href: item.href\n', '        href: item.href,\n        icon: item.icon\n', 'instead'),
       ('cursor-pointer items-center border-b px-3', 'cursor-pointer items-center gap-2 border-b px-3', 'instead'),
       ('              {item.label}\n', '              {item.icon && ' + ICON + '}\n              {item.label}\n', 'instead'))
insert('app/(main)/settings/SettingsContent.tsx',
       ('  title: string\n', '  icon?: React.ReactNode\n'),
       ('          <h1 className="hidden text-xl md:block">{props.title}</h1>\n', '          {props.icon && <span className="hidden md:block">{props.icon}</span>}\n          <h1 className="hidden text-xl md:block">{props.title}</h1>\n', 'instead'))
insert('app/(main)/settings/SettingsNavPage.tsx', ICON_IMPORT,
       ('        label: t(item.messageKey)\n', '        label: t(item.messageKey),\n        icon: item.icon\n', 'instead'),
       ('                <span>{item.label}</span>\n', '                <span className="flex items-center gap-2">\n                  {item.icon && ' + ICON + '}\n                  {item.label}\n                </span>\n', 'instead'))
insert('app/(main)/SideRailContent.tsx',
       ("'border-primary/30 h-16 px-1 py-2'", "'border-primary/30 min-h-16 px-1 py-2' /* FreeLibrary: one more line */", 'instead'))
insert('contexts/MediaContext.tsx',
       ("import MediaPlayerContainer from '@/components/player/MediaPlayerContainer'\n", "import { useHeldPlay } from '@/components/free-library/useHeldPlay'\n"),
       ('  const playItem = useCallback(\n', '  const playNow = useCallback(\n', 'instead'),
       ('      await playerControls.load(libraryItem, episodeId, startTime)\n    },\n    [playerControls]\n  )\n', '  // FreeLibrary: a book that is not on the server yet waits for its files\n  const playItem = useHeldPlay(playNow)\n'))
insert('components/app/VersionFooter.tsx',
       ("'use client'\n\n", "import FreeLibraryVersion from '@/components/free-library/FreeLibraryVersion'\n"),
       ('            </a>\n          ) : null}\n', '          <FreeLibraryVersion newServer={hasUpdate ? versionData?.latestVersion : undefined} variant="row" />\n'),
       ('\n      <ChangelogModal isOpen', '\n      <FreeLibraryVersion newServer={hasUpdate ? versionData?.latestVersion : undefined} variant="compact" />\n      <ChangelogModal isOpen', 'instead'))
insert('app/(main)/UserAppBarNav.tsx',
       ("'use client'\n\n", "import { useStopListItem } from '@/components/free-library/useStopListItem'\n"),
       ("  const allMenuItems = useMemo(() => buildAppBarNavMenuItems({ username, t }), [t, username])\n",
        "  const withStopLists = useStopListItem()\n  const allMenuItems = useMemo(() => withStopLists(buildAppBarNavMenuItems({ username, t })), [t, username, withStopLists])\n", 'instead'))
insert('app/(main)/account/page.tsx',
       ("import TextInput from '@/components/ui/TextInput'\n", "import FreeLibraryAccountLink from '@/components/free-library/FreeLibraryAccountLink'\n"),
       ('        <div className="bg-border h-px w-full" />\n', '        <FreeLibraryAccountLink />\n'))
ITEM = 'app/(main)/library/[library]/item/[item]/'
insert(ITEM + 'LibraryItemClient.tsx',
       ("import { clearPodcastDownloadQueueAction } from '@/app/actions/mediaActions'\n",
        "import { withoutRatings } from '@/components/free-library/description'\n"
        "import FreeLibraryBookStars from '@/components/free-library/FreeLibraryBookStars'\n"
        "import FreeLibraryProgress from '@/components/free-library/FreeLibraryProgress'\n"
        "import FreeLibrarySeriesLine from '@/components/free-library/FreeLibrarySeriesLine'\n"
        "import FreeLibrarySimilar from '@/components/free-library/FreeLibrarySimilar'\n"),
       ('                {bookSeries.length > 0 && (\n                  <div>\n', '                {bookSeries.length > 0 && (\n                  <FreeLibrarySeriesLine itemId={libraryItem.id} libraryId={library.id} series={bookSeries}>\n                  <div>\n', 'instead'),
       ('                      )\n                    })}\n                  </div>\n                )}\n', '                      )\n                    })}\n                  </div>\n                  </FreeLibrarySeriesLine>\n                )}\n', 'instead'),
       ('          <div className="flex flex-col gap-6 md:flex-row md:gap-8">\n', '          <div className="free-library-page flex flex-col gap-6 md:flex-row md:gap-8">\n', 'instead'),
       ('shrink-0 items-start justify-center md:w-52 md:max-w-52 md:justify-start">', 'shrink-0 flex-col items-stretch gap-3 md:w-52 md:max-w-52">', 'instead'),
       ('                onPlay={handlePlay}\n              />\n            </div>\n', '                onPlay={handlePlay}\n              />\n              <FreeLibraryBookStars itemId={libraryItem.id} />\n            </div>\n', 'instead'),
       ('              {showProgressPanel && userProgress && (\n                <LibraryItemProgressPanel\n', '              {showProgressPanel && userProgress && (\n                <FreeLibraryProgress itemId={libraryItem.id}>\n                <LibraryItemProgressPanel\n', 'instead'),
       ("                  dateFormat={serverSettings?.dateFormat ?? 'MM/dd/yyyy'}\n                />\n              )}\n", "                  dateFormat={serverSettings?.dateFormat ?? 'MM/dd/yyyy'}\n                />\n                </FreeLibraryProgress>\n              )}\n", 'instead'),
       ('              <div className="mt-6 flex flex-col gap-4">\n                {isBookWithAudio && (\n', '              <FreeLibrarySimilar itemId={libraryItem.id} libraryId={library.id} />\n\n              <div className="mt-6 flex flex-col gap-4">\n                {isBookWithAudio && (\n', 'instead'),
       ('{description && <ExpandableHtml html={description} ', '{withoutRatings(description) && <ExpandableHtml html={withoutRatings(description)} ', 'instead'))
insert(ITEM + 'LibraryItemActionButtons.tsx',
       ("'use client'\n\n", "import FreeLibraryItemButtons from '@/components/free-library/FreeLibraryItemButtons'\nimport FreeLibraryMainButtons from '@/components/free-library/FreeLibraryMainButtons'\nimport { FreeLibraryWishButton } from '@/components/free-library/FreeLibraryWish'\n"),
       ('      <div className="flex flex-wrap items-center justify-start gap-1 pt-4">\n', '        <FreeLibraryMainButtons libraryItem={libraryItem} canPlay={showPlayButton} isPlaying={isItemPlaying} onPlay={onPlay} onRead={handleReadEBook}>\n'),
       ('        {showQueueBtn && (\n', '        </FreeLibraryMainButtons>\n\n        <FreeLibraryWishButton itemId={libraryItem.id} />\n        {showQueueBtn && (\n', 'instead'),
       ('            menuWidth={148}\n', '            autoWidth\n'),
       ("        action: item.func ?? '',\n", '        ...(item.own && { own: true }),\n'),
       ('            className="bg-primary mx-0.5 h-9 w-9 border border-gray-600"\n          />\n        )}\n', "\n        <FreeLibraryItemButtons itemId={libraryItem.id} libraryId={libraryItem.libraryId} title={libraryItem.media.metadata.title ?? ''} />\n"))
insert('app/(main)/library/[library]/playlist/[playlist]/PlaylistClient.tsx',
       ("import PlaylistEditModal from '@/components/modals/PlaylistEditModal'\n", "import { FreeLibraryWishPanel } from '@/components/free-library/FreeLibraryWish'\n"),
       ('          {playlist.description && <p className="text-foreground-muted px-2">{playlist.description}</p>}\n',
        '          <FreeLibraryWishPanel playlistId={playlist.id} libraryId={playlist.libraryId} items={orderedItems} />\n'))
insert('components/widgets/compilation/CompilationItemListRow.tsx',
       ("import PreviewCover from '@/components/covers/PreviewCover'\n", "import { FreeLibraryWishState } from '@/components/free-library/FreeLibraryWish'\n"),
       ('px-1e truncate text-[0.75em] md:text-[0.875em]">{itemDuration}</p>}\n', '              {!episode && <div className="px-1e"><FreeLibraryWishState itemId={libraryItem.id} /></div>}\n'))
insert(ITEM + 'LibraryItemDetails.tsx',
       ("'use client'\n\n", "import FreeLibraryOtherVoices from '@/components/free-library/FreeLibraryOtherVoices'\n"),
       ('value={bookMetadata.narrators} filterKey="narrators" libraryId={libraryItem.libraryId} />\n', 'value={bookMetadata.narrators} filterKey="narrators" libraryId={libraryItem.libraryId} after={<FreeLibraryMainMark itemId={libraryItem.id} libraryId={libraryItem.libraryId} />} />\n', 'instead'),
       ("import FreeLibraryOtherVoices from '@/components/free-library/FreeLibraryOtherVoices'\n", "import FreeLibraryMainMark from '@/components/free-library/FreeLibraryMainMark'\nimport { useAwaySize } from '@/components/free-library/itemInfo'\nimport type { ReactNode } from 'react'\n"),
       ("      <DetailRow label={t('LabelDuration')} value={formatDuration(duration || 0, t)} />\n", "      {!!duration && <DetailRow label={t('LabelDuration')} value={formatDuration(duration, t)} />}\n", 'instead'),
       ('  const size = libraryItem.media.size || 0\n', '  const awaySize = useAwaySize(libraryItem.id)\n  const size = awaySize ?? (libraryItem.media.size || 0)\n', 'instead'),
       ('function DetailRow({ label, value, filterKey, libraryId }: DetailRowProps) {', 'function DetailRow({ label, value, filterKey, libraryId, after }: DetailRowProps & { after?: ReactNode }) {', 'instead'),
       ('<div className="flex-1 text-base">{displayValue}</div>', '<div className="flex-1 text-base">\n        {displayValue}\n        {after}\n      </div>', 'instead'),
       ('} after={<FreeLibraryMainMark itemId={libraryItem.id} libraryId={libraryItem.libraryId} />} />\n', '          <FreeLibraryOtherVoices itemId={libraryItem.id} libraryId={libraryItem.libraryId} title={bookMetadata.title ?? \'\'} author={(bookMetadata.authors ?? []).map((author) => author.name).join(\', \')} />\n'))
# the icon "files are on the server" and the progress of a download, on the covers of single books
BADGE = [("'use client'\n\n", "import FreeLibraryBadge from '@/components/free-library/FreeLibraryBadge'\n"),
         ('        cover={\n          <MediaCardCover\n', '        cover={\n          <>\n          <MediaCardCover\n', 'instead'),
         ('            showProgressBar={showProgressBar}\n          />\n        }\n',
          '            showProgressBar={showProgressBar}\n          />\n          <FreeLibraryBadge itemId={libraryItem.id} libraryId={libraryItem.libraryId} />\n          </>\n        }\n', 'instead')]
insert('components/widgets/media-card/MediaCard.tsx',
       *BADGE,
       ("import FreeLibraryBadge from '@/components/free-library/FreeLibraryBadge'\n", "import FreeLibraryVoicePicker from '@/components/free-library/FreeLibraryVoicePicker'\nimport { FreeLibraryWhyMark } from '@/components/free-library/FreeLibraryWhy'\n"),
       ('          <FreeLibraryBadge itemId={libraryItem.id} libraryId={libraryItem.libraryId} />\n', '          <FreeLibraryWhyMark libraryItem={libraryItem} bare={!isAlternativeBookshelfView && !isAuthorBookshelfView} />\n'),
       ('            overlayModeOverride={overlayMode}\n          />\n        }\n      />\n', """
      {!isPodcast && (
        <FreeLibraryVoicePicker
          itemId={libraryItem.id}
          libraryId={libraryItem.libraryId}
          title={title}
          author={author}
          anchor={cardFrameRef}
          hovering={isHovering && showPlayButton && !isMoreMenuOpen && overlayMode === 'hover'}
        />
      )}
"""))
# the module's items in a menu are told from the stock ones; the submenu is placed by its own item, not by counting rows
insert('components/ui/ContextMenu.tsx',
       ("            {item.subitems.length > 0 ? (\n", '''            {item.own ? (
              // ticks and one button for all of them
              <FreeLibraryMenuForm
                choices={item.subitems}
                focus={focusedSubIndex >= 0}
                onApply={(data) => onSubItemClick?.(item.subitems![0].action, data as unknown as Record<string, T>)}
                onEscape={() => {
                  onCloseSubmenu?.()
                  document.querySelector<HTMLElement>(`[aria-controls="${menuId}"]`)?.focus()
                }}
              />
            ) : item.subitems.length > 0 ? (
''', 'instead'),
       ('            role="menu"\n            aria-label={`${item.text} submenu`}\n', '            role={item.own ? \'dialog\' : \'menu\'}\n            aria-label={`${item.text} submenu`}\n', 'instead'),
       ('querySelector<HTMLElement>(\'[role="menu"]\')', 'querySelector<HTMLElement>(\'[role="menu"], [role="dialog"]\')', 'instead'),
       ("    pendingCloseRef.current = openSubmenuIndex\n  }, [openSubmenuIndex])\n", "    // FreeLibrary: ticks are not lost when the pointer slips off\n    if (openSubmenuIndex === null || !items[openSubmenuIndex]?.own) pendingCloseRef.current = openSubmenuIndex\n  }, [items, openSubmenuIndex])\n", 'instead'),
       ("import { createPortal } from 'react-dom'\n", "import FreeLibraryMenuItem from '@/components/free-library/FreeLibraryMenuItem'\nimport FreeLibraryMenuForm from '@/components/free-library/FreeLibraryMenuForm'\n"),
       ('  tooltip?: string\n  subitems?: ContextMenuSubitem<T>[]\n', '  /** FreeLibrary: an item of the module */\n  own?: boolean\n'),
       ('    item.subitems ? (\n      <div key={index}>\n', '    item.subitems ? (\n      <div key={index} className="relative">\n', 'instead'),
       ('              top: `${index * 28}px`, // index * (text-xs line-height + py-1.5)\n', "              top: '-5px', // the padding and the border of the submenu: its first line stands level with this item\n              ...(submenuBelow !== null && { top: '100%', right: 'auto', left: `${submenuBelow}px`, width: 'max-content', maxWidth: 'calc(100vw - 8px)' }),\n", 'instead'),
       ("  const [menuActualWidth, setMenuActualWidth] = useState(menuWidth)\n", "  // FreeLibrary: on a phone a wide submenu fits on neither side; then it opens under its item, this far from the item's edge\n  const [submenuBelow, setSubmenuBelow] = useState<number | null>(null)\n"),
       ("    if (submenuEl) {\n", """      const width = submenuEl.offsetWidth
      const fits = width <= Math.max(window.innerWidth - boundingRect.right, boundingRect.left) - 4
      const left = Math.max(4, Math.min(boundingRect.right - width, window.innerWidth - 4 - width))
      setSubmenuBelow(fits ? null : left - boundingRect.left - 1)
"""),
       ("<p className={mergeClasses(autoWidth && 'whitespace-nowrap')}>{subitem.text}</p>", "<p className={mergeClasses('text-start', autoWidth && (submenuBelow === null ? 'whitespace-nowrap' : 'whitespace-normal'))}>{subitem.text}</p>", 'instead'),
       ('      {menuItems}\n', '''      {menuItems.map((node, index) =>
        items[index].own ? (
          <FreeLibraryMenuItem
            key={index}
            first={!items[index - 1]?.own}
            last={!items[index + 1]?.own}
            top={index === 0}
            bottom={index === items.length - 1}
          >
            {node}
          </FreeLibraryMenuItem>
        ) : (
          node
        )
      )}
''', 'instead'))
insert('components/ui/ContextMenuDropdown.tsx',
       ('  tooltip?: string\n  subitems?: ContextMenuDropdownSubitem<T>[]\n', '  /** FreeLibrary: an item of the module */\n  own?: boolean\n'),
       ('    tooltip: item.tooltip,\n', '    own: item.own,\n'))
insert('components/widgets/media-card/MediaCardMoreMenu.tsx',
       ('  func?: string\n', '  /** FreeLibrary: an item of the module */\n  own?: boolean\n'),
       ("    action: item.func ?? '',\n", '    own: item.own,\n'))
insert('components/widgets/media-card/MediaCardDetailView.tsx',
       ("'use client'\n\n", "import FreeLibraryCardRatings from '@/components/free-library/FreeLibraryCardRatings'\nimport FreeLibraryWhy from '@/components/free-library/FreeLibraryWhy'\nimport { FreeLibraryWishState } from '@/components/free-library/FreeLibraryWish'\n"),
       ("          {displayLineTwo || '\\u00A0'}\n        </p>\n      )}\n", '      {!isSkeleton && <FreeLibraryWhy libraryItem={libraryItem} />}\n      {!isSkeleton && <FreeLibraryWishState itemId={libraryItem.id} />}\n'),
       ('className="relative inset-s-0 z-50 mt-2 mb-2 w-full">\n',
        "      {libraryItem.mediaType === 'book' && <FreeLibraryCardRatings itemId={libraryItem.id} series={libraryItem.collapsedSeries?.libraryItemIds} isSkeleton={isSkeleton} />}\n"))
insert('components/widgets/media-card/AuthorCard.tsx',
       ("'use client'\n\n", "import FreeLibraryAuthorRating from '@/components/free-library/FreeLibraryAuthorRating'\n"),
       ("                  {numBooks} {t('LabelBooks')}\n                </p>\n", '                <FreeLibraryAuthorRating name={author.name} libraryId={author.libraryId ?? \'\'} />\n'))
insert('components/widgets/media-card/SeriesCard.tsx',
       ("'use client'\n\n", "import FreeLibraryCardRatings from '@/components/free-library/FreeLibraryCardRatings'\nimport FreeLibrarySubseries from '@/components/free-library/FreeLibrarySubseries'\n"),
       ('          {/* Progress bar */}\n', '          <FreeLibrarySubseries series={series} />\n\n          {/* Progress bar */}\n', 'instead'),
       ('mx-auto rounded-md py-[0.25em] text-center">\n', '            <FreeLibraryCardRatings itemId={series.id} series={books.map((book) => book.id)} />\n'))
insert('components/widgets/media-card/SeriesCardSkeleton.tsx',
       ("'use client'\n\n", "import FreeLibraryCardRatings from '@/components/free-library/FreeLibraryCardRatings'\n"),
       ('mx-auto rounded-md py-[0.25em] text-center">\n', '          <FreeLibraryCardRatings itemId="" isSkeleton />\n'))
insert(ITEM + 'LibraryItemCover.tsx', *BADGE)
insert('components/widgets/media-card/useMediaCardActions.ts',
       ("'use client'\n\n", "import { useFreeLibraryMenu } from '@/components/free-library/useFreeLibraryMenu'\n"),
       ("  const closeConfirm = useCallback(() => {\n", """  const freeLibraryMenu = useFreeLibraryMenu({
    itemId: libraryItem.id,
    libraryId: libraryItem.libraryId,
    title,
    author,
    items: moreMenuItems,
    onAction: handleMoreAction,
    setConfirmState
  })

  const closeConfirm = useCallback(() => {
""", 'instead'),
       ('    handleMoreAction,\n    moreMenuItems,\n    audioFileToShow', '    ...freeLibraryMenu,\n    audioFileToShow', 'instead'))
insert('app/(main)/AppBarSelectionOverlay.tsx',
       ("'use client'\n\n", "import { FreeLibraryBatchButtons, useFreeLibraryBatch } from '@/components/free-library/FreeLibraryBatch'\n"),
       ('  const handleBatchAction = (action: AppBarBatchActionId) => {\n',
        '  const handleBatchAction = (action: AppBarBatchActionId, data?: Record<string, string>) => {\n    if (freeLibrary.handleMenu(action, data)) return\n', 'instead'),
       ("  const { onBatchAction, processing, confirmState", "  const freeLibrary = useFreeLibraryBatch(selectedItems, libraryId, clearSelection)\n  const { onBatchAction, processing, confirmState", 'instead'),
       ('          {showBatchEdit && (\n', '          <FreeLibraryBatchButtons batch={freeLibrary} disabled={controlsDisabled} />\n\n          {showBatchEdit && (\n', 'instead'),
       ("selectionKind !== 'episode' && libraryItemContextMenuItems.length > 0 && (\n            <ContextMenuDropdown\n              items={libraryItemContextMenuItems}\n              size=\"small\"\n              disabled={controlsDisabled}\n              onAction={({ action }) => handleBatchAction(action as AppBarBatchActionId)}",
        "selectionKind !== 'episode' && (libraryItemContextMenuItems.length > 0 || (isMobile && freeLibrary.menuItems.length > 0)) && (\n            <ContextMenuDropdown\n              items={isMobile ? [...freeLibrary.menuItems, ...libraryItemContextMenuItems] : libraryItemContextMenuItems}\n              autoWidth={isMobile && freeLibrary.menuItems.length > 0}\n              size=\"small\"\n              disabled={controlsDisabled}\n              onAction={({ action, data }) => handleBatchAction(action as AppBarBatchActionId, data)}", 'instead'))
# sorting by ratings, on the shelf, for series and for authors
insert('hooks/useBookshelfData.ts',
       ("import { useLibrary } from '@/contexts/LibraryContext'\n", "import { onShelvesChanged } from '@/components/free-library/mainVoice'\n"),
       ("  /**\n   * Maps over loaded items, applying the updater", "  // FreeLibrary: another recording may stand for a book now; the shelf stays where it is\n  useEffect(() => onShelvesChanged(() => void reconcilePagesAfterUpdate([...pagesLoadedRef.current])), [reconcilePagesAfterUpdate])\n\n  /**\n   * Maps over loaded items, applying the updater", 'instead'))
# books of one's own in the module's library
insert('app/(main)/library/[library]/upload/UploadClient.tsx',
       ("import Alert from '@/components/widgets/Alert'\n", "import FreeLibraryUploadNote, { useFreeLibraryUpload } from '@/components/free-library/FreeLibraryUpload'\n"),
       ("  const { library } = useLibrary()\n", "  const freeLibraryUpload = useFreeLibraryUpload(library.id)\n"),
       ("    setUploadItems([...uploadItems])\n    setUploadProcessing(false)\n    setUploadFinished(true)\n", "    void freeLibraryUpload.add(\n      itemsToUpload.filter((item) => item.uploadComplete).map((item) => ({ folder: getDirectory(item), title: item.title, author: item.author, series: item.series }))\n    )\n"),
       ("      {/* First row: Folder, Media Type */}\n", "      <FreeLibraryUploadNote libraryId={library.id} upload={freeLibraryUpload} />\n      {/* First row: Folder, Media Type */}\n", 'instead'))
# series inside series: the page of a series, the page of an author, the line under the title of a book
SERIES = 'app/(main)/library/[library]/(book)/series/[series]/'
insert(SERIES + 'page.tsx',
       ("import { getData } from '@/lib/api'\n", "import { getSeriesPlace } from '@/components/free-library/serverPage'\n"),
       ("  const [series] = await getData(getSeriesOrNotFound(libraryId, seriesId))\n\n  return (\n", "  const [[series], place] = await Promise.all([getData(getSeriesOrNotFound(libraryId, seriesId)), getSeriesPlace(libraryId, seriesId)])\n\n  return (\n", 'instead'),
       ('<SeriesClient series={series} />', '<SeriesClient series={series} freeLibrary={place} />', 'instead'))
insert(SERIES + 'SeriesClient.tsx',
       ("import RssFeedOpenCloseModal from '@/components/modals/RssFeedOpenCloseModal'\n", "import type { SeriesPlace } from '@/components/free-library/api'\nimport FreeLibrarySeriesPage from '@/components/free-library/FreeLibrarySeriesPage'\n"),
       ('interface SeriesClientProps {\n  series: Series\n', '  /** FreeLibrary: the series inside, and those it is part of */\n  freeLibrary?: SeriesPlace | null\n'),
       ('SeriesClient({ series: seriesProp }: ', 'SeriesClient({ series: seriesProp, freeLibrary }: ', 'instead'),
       ('      <BookshelfClient entityType="items" queryOverride={seriesBooksQuery} registerToolbar={false} />\n', '      {freeLibrary ? (\n        <FreeLibrarySeriesPage place={freeLibrary} />\n      ) : (\n        <BookshelfClient entityType="items" queryOverride={seriesBooksQuery} registerToolbar={false} />\n      )}\n', 'instead'))
insert('app/(main)/library/[library]/(book)/authors/[author]/AuthorClient.tsx',
       ("import AuthorImage from '@/components/covers/AuthorImage'\n", "import type { SeriesNode } from '@/components/free-library/api'\nimport SeriesSection from '@/components/free-library/SeriesSection'\n"),
       ('      {series.map((bookSeries) => {\n', '        // FreeLibrary: a series with others inside\n        const { tree } = bookSeries as typeof bookSeries & { tree?: SeriesNode }\n        if (tree) {\n          return (\n            <div key={bookSeries.id} className="mt-4 mb-6">\n              <SeriesSection node={tree} libraryId={library.id} />\n            </div>\n          )\n        }\n'))
# the lists of the module's library: a book with several recordings stands in them once
insert('lib/api.ts',
       ("import { ApiError, NetworkError, UnauthorizedError } from './apiErrors'\n", "import { askFreeLibrary } from '@/components/free-library/serverPage'\n"),
       ('export { getServerBaseUrl, serverFetch }\n', '\n/** FreeLibrary: its module answers for its own library, Audiobookshelf for all others */\nconst listRequest = async <T>(path: string): Promise<T> => (await askFreeLibrary<T>(path)) ?? apiRequest<T>(path)\n'),
       *[(f'apiRequest<{kind}>(`' + path, f'listRequest<{kind}>(`' + path, 'instead') for kind, path in (
           ('PersonalizedShelf[]', '${apiPath`/api/libraries/${libraryId}/personalized`}'),
           ('GetLibraryItemsResponse', '${apiPath`/api/libraries/${libraryId}/items`}$'),
           ('SearchLibraryResponse', '${apiPath`/api/libraries/${libraryId}/search`}'),
           ('Author', '${apiPath`/api/authors/${authorId}`}$'),
           ('GetSeriesResponse', '${apiPath`/api/libraries/${libraryId}/series`}'),
           ('GetAuthorsResponse', '${apiPath`/api/libraries/${libraryId}/authors`}'))])
insert('app/(main)/library/[library]/LibrarySortSelect.tsx',
       ("import Dropdown, { DropdownItem } from '@/components/ui/Dropdown'\n", "import { isRatingSort, useRatingSorts } from '@/components/free-library/shelfSort'\n"),
       ("  const { orderBy, orderDesc, seriesSortBy", "  const { library, orderBy, orderDesc, seriesSortBy", 'instead'),
       ("    currentSortDesc = authorSortDesc\n  }\n", "\n  const ratingSorts = useRatingSorts(library.id, entityType, currentSortBy)\n"),
       ("          updateSetting(descKey as LibrarySettingKey, false)\n        }\n", "        // the best first\n        if (isRatingSort(val)) updateSetting(descKey as LibrarySettingKey, true)\n"),
       ("  const availableItems = useMemo(() => {\n", "  const stockItems = useMemo(() => {\n", 'instead'),
       ("seriesPageItems, authorPageItems, podcastItems, seriesItems, bookItems])\n", "  const availableItems = useMemo(() => [...stockItems, ...ratingSorts], [ratingSorts, stockItems])\n"))
insert('lib/libraryMediaTypeSortFilter.ts',
       ("import type { Library } from '@/types/api'\n", "import { isRatingSort } from '@/components/free-library/shelfSort'\n"),
       ("  const updates = getLibrarySortFilterUpdates({ orderBy: sort ?? '', filterBy", "  // another library has no ratings to sort by\n  if (isRatingSort(sort)) {\n    params.delete('sort')\n    params.delete('desc')\n  }\n\n  const updates = getLibrarySortFilterUpdates({ orderBy: sort ?? '', filterBy", 'instead'))
# choosing books by several conditions at once
insert('app/(main)/library/[library]/[entityType]/BookshelfClient.tsx',
       ("import Btn from '@/components/ui/Btn'\n", "import { FreeLibraryPickNothing, FreeLibraryPickShelf, useIsPicked } from '@/components/free-library/FreeLibraryPick'\n"),
       ("  const query = queryOverride ?? defaultQuery\n", "  // FreeLibrary: the shelf with all the books can be narrowed by the module\n  const canPick = entityType === 'items' && !usesExternalQuery && !onIssuesPage\n  const isPicked = useIsPicked() && canPick\n"),
       ('  return (\n    <div\n      ref={containerRef}\n', '  return (\n    <FreeLibraryPickShelf on={canPick}>\n    <div\n      ref={containerRef}\n', 'instead'),
       ("              {entityType === 'items' && !onIssuesPage && filterBy === 'all' ? (\n", "              {isPicked ? (\n                <FreeLibraryPickNothing />\n              ) : entityType === 'items' && !onIssuesPage && filterBy === 'all' ? (\n", 'instead'),
       ('        </div>\n      )}\n    </div>\n  )\n}\n', '        </div>\n      )}\n    </div>\n    </FreeLibraryPickShelf>\n  )\n}\n', 'instead'))
insert('app/(main)/library/[library]/Toolbar.tsx',
       ("import ContextMenuDropdown from '@/components/ui/ContextMenuDropdown'\n", "import { useIsPicked } from '@/components/free-library/FreeLibraryPick'\n"),
       ("  const isIssuesPage = isLibraryIssuesPage(pathname)\n", "  const isPicked = useIsPicked() // FreeLibrary: then an empty shelf is not an empty library\n"),
       ("  const isBookshelfEmpty = itemCount === 0 && activeFilter === 'all'\n", "  const isBookshelfEmpty = itemCount === 0 && activeFilter === 'all' && !(isPicked && pathname.endsWith('/items'))\n", 'instead'))
insert('app/(main)/library/[library]/ItemsToolbarExtras.tsx',
       ("'use client'\n\n", "import { FreeLibraryPickButton } from '@/components/free-library/FreeLibraryPick'\n"),
       ('    <>\n', '      {!onIssuesPage && <FreeLibraryPickButton />}\n'))
insert('hooks/useBookshelfQuery.ts',
       ("import { LibrarySettingKey, useLibrary } from '@/contexts/LibraryContext'\n", "import { usePickParam } from '@/components/free-library/pick'\n"),
       ("  const isIssuesPage = isLibraryIssuesPage(pathname)\n", "  const pick = usePickParam(library.id) // FreeLibrary\n"),
       ("          params.set('collapseseries', '1')\n        }\n", "        if (pick && !isIssuesPage) params.set('pick', pick)\n"),
       ("    authorSortDesc,\n    isIssuesPage\n", "    authorSortDesc,\n    isIssuesPage,\n    pick\n", 'instead'))
en = json.loads((here / 'locales/en-us.json').read_text(encoding='utf-8'))
for f in sorted((here / 'locales').glob('*.json')):
    own = json.loads(f.read_text(encoding='utf-8'))
    if set(own) != set(en):
        sys.exit(f'{f.name}: keys differ from en-us.json: {sorted(set(own) ^ set(en))}')
    target = client / 'src/locales' / f.name
    d = {**json.loads(target.read_text(encoding='utf-8')), **own}
    target.write_text(json.dumps(dict(sorted(d.items())), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print('Free Library page added')
