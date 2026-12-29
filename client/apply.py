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
       ("href: '/settings/authentication' }", ",\n  { messageKey: 'HeaderFreeLibrary', href: '/settings/free-library' }"))
insert('app/(main)/account/page.tsx',
       ("import TextInput from '@/components/ui/TextInput'\n", "import FreeLibraryAccountLink from '@/components/free-library/FreeLibraryAccountLink'\n"),
       ('        <div className="bg-border h-px w-full" />\n', '        <FreeLibraryAccountLink />\n'))
ITEM = 'app/(main)/library/[library]/item/[item]/'
insert(ITEM + 'LibraryItemClient.tsx',
       ("import { clearPodcastDownloadQueueAction } from '@/app/actions/mediaActions'\n",
        "import { withoutRatings } from '@/components/free-library/description'\n"
        "import FreeLibraryBookStars from '@/components/free-library/FreeLibraryBookStars'\n"
        "import FreeLibraryItemPanel from '@/components/free-library/FreeLibraryItemPanel'\n"),
       ('shrink-0 items-start justify-center md:w-52 md:max-w-52 md:justify-start">', 'shrink-0 flex-col items-stretch gap-3 md:w-52 md:max-w-52">', 'instead'),
       ('                onPlay={handlePlay}\n              />\n            </div>\n', '                onPlay={handlePlay}\n              />\n              <FreeLibraryBookStars itemId={libraryItem.id} />\n            </div>\n', 'instead'),
       ('                onSelectBookmark={handleSelectBookmark}\n              />\n', '\n              <FreeLibraryItemPanel itemId={libraryItem.id} libraryId={library.id} title={metadata.title ?? \'\'} />\n'),
       ('{description && <ExpandableHtml html={description} ', '{withoutRatings(description) && <ExpandableHtml html={withoutRatings(description)} ', 'instead'))
insert(ITEM + 'LibraryItemActionButtons.tsx',
       ("'use client'\n\n", "import FreeLibraryRatings from '@/components/free-library/FreeLibraryRatings'\n"),
       ('            className="bg-primary mx-0.5 h-9 w-9 border border-gray-600"\n          />\n        )}\n', '\n        <FreeLibraryRatings itemId={libraryItem.id} />\n'))
insert(ITEM + 'LibraryItemDetails.tsx',
       ("'use client'\n\n", "import FreeLibraryOtherVoices from '@/components/free-library/FreeLibraryOtherVoices'\n"),
       ('value={bookMetadata.narrators} filterKey="narrators" libraryId={libraryItem.libraryId} />\n', '          <FreeLibraryOtherVoices itemId={libraryItem.id} libraryId={libraryItem.libraryId} title={bookMetadata.title ?? \'\'} author={(bookMetadata.authors ?? []).map((author) => author.name).join(\', \')} />\n'))
insert('components/widgets/media-card/MediaCard.tsx',
       ("'use client'\n\n", "import FreeLibraryVoicePicker from '@/components/free-library/FreeLibraryVoicePicker'\n"),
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
insert('components/widgets/media-card/MediaCardDetailView.tsx',
       ("'use client'\n\n", "import FreeLibraryCardRatings from '@/components/free-library/FreeLibraryCardRatings'\n"),
       ('className="relative inset-s-0 z-50 mt-2 mb-2 w-full">\n',
        "      {libraryItem.mediaType === 'book' && <FreeLibraryCardRatings itemId={libraryItem.id} isSkeleton={isSkeleton} />}\n"))
insert('components/widgets/media-card/MediaCardCover.tsx',
       ("'use client'\n\n", "import FreeLibraryBadge from '@/components/free-library/FreeLibraryBadge'\n"),
       ('          ) : null}\n        </div>\n      )}\n\n', '      <FreeLibraryBadge itemId={libraryItem?.id} />\n\n'))
en = json.loads((here / 'locales/en-us.json').read_text(encoding='utf-8'))
for f in sorted((here / 'locales').glob('*.json')):
    own = json.loads(f.read_text(encoding='utf-8'))
    if set(own) != set(en):
        sys.exit(f'{f.name}: keys differ from en-us.json: {sorted(set(own) ^ set(en))}')
    target = client / 'src/locales' / f.name
    d = {**json.loads(target.read_text(encoding='utf-8')), **own}
    target.write_text(json.dumps(dict(sorted(d.items())), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print('Free Library page added')
