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
    """changes: (text that must occur exactly once, what to put after it)"""
    path = client / 'src' / file
    text = path.read_text(encoding='utf-8')
    if 'ree-library' in text or 'FreeLibrary' in text:
        return
    for old, new in changes:
        if text.count(old) != 1:
            sys.exit(f'{file} changed, not found: {old.strip()}')
        text = text.replace(old, old + new)
    path.write_text(text, encoding='utf-8')


insert('app/(main)/settings/settingsNavItems.ts',
       ("    | 'HeaderAuthentication'\n", "    | 'HeaderFreeLibrary'\n"),
       ("href: '/settings/authentication' }", ",\n  { messageKey: 'HeaderFreeLibrary', href: '/settings/free-library' }"))
insert('app/(main)/account/page.tsx',
       ("import TextInput from '@/components/ui/TextInput'\n", "import FreeLibraryAccountLink from '@/components/free-library/FreeLibraryAccountLink'\n"),
       ('        <div className="bg-border h-px w-full" />\n', '        <FreeLibraryAccountLink />\n'))
insert('app/(main)/library/[library]/item/[item]/LibraryItemClient.tsx',
       ("import { clearPodcastDownloadQueueAction } from '@/app/actions/mediaActions'\n", "import FreeLibraryItemPanel from '@/components/free-library/FreeLibraryItemPanel'\n"),
       ('                onSelectBookmark={handleSelectBookmark}\n              />\n', '\n              <FreeLibraryItemPanel itemId={libraryItem.id} libraryId={library.id} />\n'))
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
