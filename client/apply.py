#!/usr/bin/env python3
"""Put the Free Library page into a checkout of audiobookshelf-client-react.

Stops with an error if the client changed so much that a place to insert was not found."""
import json
import pathlib
import shutil
import sys

here, client = pathlib.Path(__file__).resolve().parent, pathlib.Path(sys.argv[1])
shutil.copytree(here / 'overlay', client, dirs_exist_ok=True)
nav = client / 'src/app/(main)/settings/settingsNavItems.ts'
text = nav.read_text(encoding='utf-8')
if 'HeaderFreeLibrary' not in text:
    for old, new in (("    | 'HeaderAuthentication'\n", "    | 'HeaderAuthentication'\n    | 'HeaderFreeLibrary'\n"),
                     ("href: '/settings/authentication' }\n", "href: '/settings/authentication' },\n  { messageKey: 'HeaderFreeLibrary', href: '/settings/free-library' }\n")):
        if text.count(old) != 1:
            sys.exit(f'settingsNavItems.ts changed, not found: {old.strip()}')
        text = text.replace(old, new)
    nav.write_text(text, encoding='utf-8')
en = json.loads((here / 'locales/en-us.json').read_text(encoding='utf-8'))
for f in sorted((here / 'locales').glob('*.json')):
    own = json.loads(f.read_text(encoding='utf-8'))
    if set(own) != set(en):
        sys.exit(f'{f.name}: keys differ from en-us.json: {sorted(set(own) ^ set(en))}')
    target = client / 'src/locales' / f.name
    d = {**json.loads(target.read_text(encoding='utf-8')), **own}
    target.write_text(json.dumps(dict(sorted(d.items())), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print('Free Library page added')
