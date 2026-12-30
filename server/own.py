"""Books that people put into the library themselves, through the upload form or right into the folder.

Audiobookshelf does not watch this folder, because the module changes files there all the time. So the module looks for
such books and asks for a scan. They stay ordinary books of Audiobookshelf: the module neither changes nor shares them."""
import json
import logging
import os
import re
import threading
import unicodedata
import zlib

log = logging.getLogger('freelib')
AUDIO = ('.mp3', '.m4b', '.m4a', '.flac', '.opus', '.ogg', '.oga', '.mp4', '.aac', '.wma', '.aiff', '.aif', '.wav', '.webm', '.webma', '.mka', '.awb', '.caf', '.mpeg', '.mpg')
OURS = re.compile(r'\d\d/\d+(/.*)?|\.free-library(/.*)?')  # 10/1000010 and the module's own folder for downloads


class Own:
    """Part of Module: uses its state, busy and scan()."""
    own_last = own_thread = None

    def own_sign(self):
        """Changes together with the audio files that are not the module's; empty: there are none"""
        root, found = self.st.get('path'), []
        for folder, dirs, files in os.walk(root):
            rel = os.path.relpath(folder, root).replace(os.sep, '/')
            dirs[:] = [d for d in dirs if not OURS.fullmatch(d if rel == '.' else f'{rel}/{d}')]
            for f in files:
                if f.lower().endswith(AUDIO):
                    try:
                        x = os.stat(os.path.join(folder, f))
                    except OSError:
                        continue  # deleted just now
                    found.append((rel, f, x.st_size, int(x.st_mtime)))
        return f"{zlib.crc32(json.dumps(sorted(found)).encode('utf-8', 'surrogateescape')):08x}" if found else ''

    def watch_own(self):
        """Once a minute. A change that stays the same for a minute is complete: nobody is copying any more."""
        if self.own_thread and self.own_thread.is_alive() or not os.path.isdir(self.st.get('path') or ''):
            return
        sign = self.own_sign()
        if sign == self.st.get('own_seen'):
            self.own_last = None
        elif sign != self.own_last:
            self.own_last = sign
        else:
            self.take_own()

    def take_own(self):
        """Scan the library; answers the thread that does it."""
        def work():
            try:
                with self.busy:
                    sign = self.own_sign()
                    self.scan(len(self.st.q('select id from items')))
                    self.st.set('own_seen', sign)
                    self.shelves.clear()
            except Exception as x:
                log.warning('own books: %s', x, exc_info=not isinstance(x, (self.Fail, OSError)))
        self.own_thread = threading.Thread(target=work, daemon=True, name='own-books')
        self.own_thread.start()
        return self.own_thread

    def uploaded(self, me, x):
        """The form has uploaded books. This library takes titles and authors only from metadata.json, so what was typed into the form goes there.
        Answers the new cards, or done=False when the library is busy; then watch_own() does it later."""
        if me['type'] not in ('root', 'admin') and not (me.get('permissions') or {}).get('upload') or x.get('library') != self.st.get('library_id') or not self.st.get('path'):
            raise self.Fail('forbidden')
        root, new = os.path.realpath(self.st.get('path')), []
        for b in x['books'][:200]:
            rel = os.path.normpath(unicodedata.normalize('NFC', str(b['folder']))).replace(os.sep, '/')
            folder = os.path.realpath(os.path.join(root, rel))
            if OURS.fullmatch(rel) or not folder.startswith(root + os.sep) or not os.path.isdir(folder):
                continue
            new.append(rel)
            path = os.path.join(folder, 'metadata.json')
            title, author, series = (str(b.get(k) or '').strip()[:500] for k in ('title', 'author', 'series'))
            if title and not os.path.exists(path):  # the uploaded one knows better
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump({'title': title, **({'authors': [author]} if author else {}), **({'series': [series]} if series else {})}, f, ensure_ascii=False, indent=2)
        if not new:
            return dict(done=False, items=[])
        if self.own_thread and self.own_thread.is_alive():
            self.own_thread.join(20)
        thread = self.take_own()
        thread.join(40)
        if thread.is_alive():
            return dict(done=False, items=[])
        found = {i['relPath'].replace('\\', '/'): i for i in self.api('GET', f"/api/libraries/{self.st.get('library_id')}/items?limit=0&minified=1", timeout=120)['results']}
        items = [dict(item=found[r]['id'], title=found[r]['media']['metadata'].get('title') or r) for r in new if r in found]
        return dict(done=len(items) == len(new), items=items)
