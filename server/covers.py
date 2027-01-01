"""Covers from the catalog. A catalog may come as an archive: db/catalog.sqlite.gz, covers/50/1250.jpg and a manifest.

The covers are kept in the data folder and copied into the folders of the books as cover.jpg, where Audiobookshelf looks for them.
A cover that somebody has chosen in Audiobookshelf stays. Every server takes the covers from the catalog, so they are not a part of
the link to a book.
"""
import gzip
import hashlib
import json
import logging
import os
import re
import shutil
import tarfile

from catalog import COVER
from forever import verify

MAX_COVER, MAX_COVERS = 30 << 20, 40 << 30
log = logging.getLogger('freelib')
COVER_TABLES = 'create table if not exists covers (item integer primary key, sha text not null); create trigger if not exists covers_gone after delete on items begin delete from covers where item=old.id; end;'


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


class Covers:
    """Part of the module, see freelib.py"""

    def unpack(self, raw, db, key=None):
        """An archive with the covers: its database goes to db, the covers wait in a folder. False: not an archive.
        key: whose signature it must have. The archive comes from outside, so only what is expected there is taken, and nothing is written outside of the folder."""
        if not tarfile.is_tarfile(raw):
            return False
        wait = self.file('incoming.covers')
        shutil.rmtree(wait, ignore_errors=True)
        os.makedirs(wait)
        man, sig, packed, total, gone = None, b'', None, 0, []
        with tarfile.open(raw, 'r:') as t:
            for m in t:
                if not m.isfile():
                    continue
                if m.name == 'manifest.json' and m.size < 1 << 20:
                    man = t.extractfile(m).read()
                elif m.name == 'manifest.sig' and m.size < 1 << 10:
                    sig = t.extractfile(m).read()
                elif m.name == 'removed.txt' and m.size < 1 << 26:
                    gone = [x for x in t.extractfile(m).read().decode().split('\n') if re.fullmatch(COVER, x) and '..' not in x]
                elif m.name == 'db/catalog.sqlite.gz':
                    packed = raw + '.db'
                    with open(packed, 'wb') as f:
                        shutil.copyfileobj(t.extractfile(m), f, 1 << 20)
                elif re.fullmatch(COVER, m.name) and '..' not in m.name and m.size <= MAX_COVER:
                    total += m.size
                    if total > MAX_COVERS or shutil.disk_usage(wait).free < (1 << 28) + m.size:
                        raise self.Fail('file_too_big')
                    path = os.path.join(wait, m.name)
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with open(path, 'wb') as f:
                        shutil.copyfileobj(t.extractfile(m), f, 1 << 20)
        try:
            if key and not (man and verify(key, man, sig)):
                raise self.Fail('bad_signature')
            man = json.loads(man or b'null')
            if not packed or not isinstance(man, dict):
                raise self.Fail('database_damaged')
            said = next((x.get('sha256') for x in man.get('files', []) if x.get('path') == 'db/catalog.sqlite.gz'), None)
            if said != sha(packed):
                raise self.Fail('database_damaged')
            if man.get('kind') == 'update' and (not self.cat or self.cat.meta.get('version') != man.get('base_version')):
                raise self.Fail('update_order', version=str(man.get('base_version')))
            with open(os.path.join(wait, 'about.json'), 'w', encoding='utf-8') as f:
                json.dump(dict(full=man.get('kind') != 'update', gone=gone), f)
            with gzip.open(packed) as f, open(db, 'wb') as o:
                n = 0
                while b := f.read(1 << 20):
                    n += len(b)
                    if n > 4 << 30:
                        raise self.Fail('file_too_big')
                    o.write(b)
        except BaseException:
            shutil.rmtree(wait, ignore_errors=True)
            raise
        finally:
            if packed:
                os.remove(packed)
        return True

    def covers_take(self):
        """The catalog is in use now, so are its covers."""
        wait, home = self.file('incoming.covers'), self.file('covers')
        if not os.path.isfile(os.path.join(wait, 'about.json')):
            return
        about = json.load(open(os.path.join(wait, 'about.json'), encoding='utf-8'))
        new = os.path.join(wait, 'covers')
        os.makedirs(new, exist_ok=True)
        if about['full']:
            shutil.rmtree(home, ignore_errors=True)
            os.replace(new, home)
        else:
            for folder, _, names in os.walk(new):
                to = os.path.join(home, os.path.relpath(folder, new))
                os.makedirs(to, exist_ok=True)
                for n in names:
                    os.replace(os.path.join(folder, n), os.path.join(to, n))
            for x in about['gone']:
                try:
                    os.remove(self.file(x))
                except FileNotFoundError:
                    pass
        shutil.rmtree(wait, ignore_errors=True)

    def covers_count(self):
        """Books of the catalog that have a cover on this server."""
        if self.covers_seen[0] is not self.cat:
            has = lambda c: c and os.path.isfile(self.file(c))  # noqa: E731
            self.covers_seen = self.cat, len({e['book']['id'] for e in self.cat.editions.values() if has(e['cover']) or has(e['book']['cover'])}) if self.cat else 0
        return self.covers_seen[1]

    def cover_place(self, i):
        """Put the cover into the folder of the book. True: something has changed there. Call it with `busy` held."""
        e, d = self.cat.editions.get(i), self.dir(i)
        src = e and next((p for c in (e['cover'], e['book']['cover']) if c and os.path.isfile(p := self.file(c))), None)
        if not src or not os.path.isdir(d):
            return False
        ours = next((r['sha'] for r in self.st.q('select sha from covers where item=?', i)), None)
        have = [n for n in os.listdir(d) if re.fullmatch(r'cover\.(jpe?g|png|webp)', n)]
        new = sha(src)
        if have:
            if sha(os.path.join(d, have[0])) != ours or ours == new:  # chosen by somebody, or the same
                return False
            for n in have:
                os.remove(os.path.join(d, n))
        path = os.path.join(d, 'cover' + os.path.splitext(src)[1].lower())
        shutil.copyfile(src, path + '.tmp')
        os.replace(path + '.tmp', path)
        self.st.q('insert or replace into covers (item,sha) values (?,?)', i, new)
        return True

    def covers_place(self):
        """In all the books. True: Audiobookshelf has to look."""
        return any([self.cover_place(r['id']) for r in self.st.q('select id from items where gone=0 order by id')])
