"""Covers from the catalog. They come in packs, .tar files with covers/50/1250.jpg inside, and are read from there without unpacking:
an index says where each one lies. So a catalog of tens of gigabytes takes its place on the disk once, and the packs are shared as they are.

The covers are copied into the folders of the books as cover.jpg, where Audiobookshelf looks for them. A cover that somebody has
chosen in Audiobookshelf stays. Every server takes the covers from the catalog, so they are not a part of the link to a book.
"""
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import tarfile
import threading

from catalog import COVER

MAX_COVER = 30 << 20
log = logging.getLogger('freelib')
COVER_TABLES = 'create table if not exists covers (item integer primary key, sha text not null, src text); create trigger if not exists covers_gone after delete on items begin delete from covers where item=old.id; end;'


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def headers(file, tell=lambda part: None):
    """(name, where, size) of the plain files of a .tar. Only the headers are read, a hundred thousand of them in a second or two; what is not plain is left to tarfile."""
    whole = os.path.getsize(file)
    with open(file, 'rb', buffering=0) as f:
        at = n = 0
        while at + 512 <= whole:
            f.seek(at)
            b = f.read(512)
            if b == bytes(512):
                return
            if b[156:157] not in b'0\0' or b[124] & 0x80 or b[345:346] not in (b'\0', b' ') and b[257:263] == b'ustar\0':
                break
            size = int(b[124:136].rstrip(b' \0') or b'0', 8)
            if sum(b) - sum(b[148:156]) + 256 != int(b[148:156].split(b'\0')[0].strip() or b'0', 8):
                raise tarfile.ReadError('a broken header')
            if at + 512 + size > whole:
                raise tarfile.ReadError('cut off')
            yield b[:100].split(b'\0')[0].decode('utf-8', 'replace'), at + 512, size
            at += 512 + (size + 511) // 512 * 512
            n += 1
            if n % 2000 == 0:
                tell(at / whole)
        else:
            return
    with tarfile.open(file, 'r:') as t:
        for m in t:
            t.members.clear()
            if m.isreg() and not m.issparse():
                yield m.name, m.offset_data, m.size


def read_index(path, packs, old=None, gone=None, tell=lambda part: None):
    """Where each cover lies. packs: [(name, path)]. What is known of a pack already is taken from the old index.
    gone: the packs are put on top of the old ones, and these covers are not there any more. The packs come from outside: nothing in them but plain covers is looked at."""
    db = sqlite3.connect(path)
    try:
        db.executescript('pragma journal_mode=off; pragma synchronous=off; create table covers (path text primary key, file text not null, at integer not null, size integer not null) without rowid;')
        known, done = set(), 0
        size_of = {n: os.path.getsize(f) for n, f in packs}
        whole = sum(size_of.values()) or 1
        if old and os.path.exists(old):
            db.execute('attach ? as old', (old,))
            known = {r[0] for r in db.execute('select distinct file from old.covers')}
            if gone is not None:
                db.execute('insert into covers select * from old.covers')
        for name, file in packs:
            tell(done / whole)
            if name in known and gone is None:
                done += size_of[name]
                db.execute('insert or replace into covers select * from old.covers where file=?', (name,))
                continue
            db.executemany('insert or replace into covers values (?,?,?,?)', (
                (x, name, at, size) for x, at, size in headers(file, lambda part: tell((done + part * size_of[name]) / whole)) if 0 < size <= MAX_COVER and re.fullmatch(COVER, x) and '..' not in x))
            done += size_of[name]
        db.executemany('delete from covers where path=?', ((x,) for x in gone or []))
        db.commit()
    finally:
        db.close()


class Covers:
    """Part of the module, see freelib.py"""
    covers_db, covers_lock = None, threading.Lock()

    def covers_index(self):
        """Call it with the lock held."""
        if not self.covers_db and os.path.exists(self.file('base/covers.db')):
            self.covers_db = sqlite3.connect(self.file('base/covers.db'), check_same_thread=False)
        return self.covers_db

    def cover_find(self, path):
        """(file, where in it, size) or None"""
        with self.covers_lock:
            r = path and (db := self.covers_index()) and db.execute('select file,at,size from covers where path=?', (path,)).fetchone()
        if r:
            pack = os.path.join(self.big('files'), r[0])
            return (pack, r[1], r[2]) if os.path.isfile(pack) else None  # the disk may be away
        old = path and self.file(path)  # unpacked by a version before 0.18
        return (old, 0, os.path.getsize(old)) if old and os.path.isfile(old) else None

    def covers_take(self):
        """The catalog is in use now, so are its covers."""
        ready, home = self.file('incoming/ready'), self.file('base')
        if not os.path.isfile(ready + '/about.json'):
            return
        with open(ready + '/about.json', encoding='utf-8') as f:
            about = json.load(f)
        with self.covers_lock:
            self.home_withdraw()
            if self.covers_db:
                self.covers_db.close()
                self.covers_db = None
            for n in ('catalog.torrent', *([] if about['covers'] else ['covers.db'])):
                if os.path.exists(os.path.join(home, n)):
                    os.remove(os.path.join(home, n))
            os.makedirs(home, exist_ok=True)
            files, came = self.big('files'), self.big('ready')
            os.makedirs(files, exist_ok=True)
            for n in os.listdir(came) if os.path.isdir(came) else []:
                os.replace(os.path.join(came, n), os.path.join(files, n))
            for n in ('covers.db', 'about.json', 'catalog.torrent'):
                if os.path.exists(f'{ready}/{n}'):
                    os.replace(f'{ready}/{n}', f'{home}/{n}')
            for n in set(os.listdir(files)) - set(about['files']):
                os.remove(os.path.join(files, n))
        if about['full']:
            shutil.rmtree(self.file('covers'), ignore_errors=True)
        else:
            for x in about['gone']:
                if re.fullmatch(COVER, x) and '..' not in x and os.path.exists(self.file(x)):
                    os.remove(self.file(x))
        shutil.rmtree(ready, ignore_errors=True)
        self.home_clear('ready')
        self.base_share()

    def base_share(self):
        """The catalog that has come by p2p is shared further: the more servers have it, the less it depends on the first one."""
        torrent = self.file('base/catalog.torrent')
        if self.p2p and os.path.exists(torrent):
            try:
                with open(torrent, 'rb') as f:
                    self.p2p.offer(f.read(), self.big('files'))
            except (OSError, RuntimeError) as x:
                log.warning('the catalog is not shared: %s', x)

    def covers_old(self):
        """A version before 0.18 kept the archive and the unpacked covers side by side: now the archive is enough."""
        tar, home = self.file('base/catalog.tar'), self.file('base')
        if not os.path.exists(tar) or os.path.exists(home + '/covers.db'):
            return
        try:
            name = 'covers_' + str(int(os.path.getmtime(tar))) + '.tar'
            read_index(home + '/covers.new', [(name, tar)])
            os.makedirs(self.big('files'), exist_ok=True)
            shutil.move(tar, os.path.join(self.big('files'), name))
            os.replace(home + '/covers.new', home + '/covers.db')
            shutil.rmtree(self.file('covers'), ignore_errors=True)
        except (OSError, tarfile.TarError, sqlite3.Error) as x:
            log.warning('the archive of the catalog: %s', x)

    def covers_count(self):
        """Books of the catalog that have a cover on this server."""
        if self.covers_seen[0] is not self.cat:
            with self.covers_lock:
                here = {r[0] for r in db.execute('select path from covers')} if (db := self.covers_index()) else set()
            old = os.path.isdir(self.file('covers'))
            has = lambda c: c and (c in here or old and os.path.isfile(self.file(c)))  # noqa: E731
            self.covers_seen = self.cat, len({e['book']['id'] for e in self.cat.editions.values() if has(e['cover']) or has(e['book']['cover'])}) if self.cat else 0
        return self.covers_seen[1]

    def cover_place(self, i):
        """Put the cover into the folder of the book. True: something has changed there. Call it with `busy` held."""
        e, d = self.cat.editions.get(i), self.dir(i)
        src, name = next(((f, c) for c in (e['cover'], e['book']['cover']) if (f := self.cover_find(c))), (None, None)) if e else (None, None)
        if not src or not os.path.isdir(d):
            return False
        mark = f'{os.path.basename(src[0])} {src[1]} {src[2]}'
        row = next(iter(self.st.q('select sha,src from covers where item=?', i)), None) or dict(sha=None, src=None)
        have = [n for n in os.listdir(d) if re.fullmatch(r'cover\.(jpe?g|png|webp)', n)]
        if have and row['src'] == mark:  # nothing to read: it is the same one
            return False
        with open(src[0], 'rb') as f:
            f.seek(src[1])
            picture = f.read(src[2])
        new = hashlib.sha256(picture).hexdigest()
        if have:
            now = sha(os.path.join(d, have[0]))
            if now != row['sha'] or now == new:  # chosen by somebody, or the same
                if now == new or row['sha']:
                    self.st.q('insert or replace into covers (item,sha,src) values (?,?,?)', i, row['sha'] or new, mark)
                return False
            for n in have:
                os.remove(os.path.join(d, n))
        path = os.path.join(d, 'cover' + os.path.splitext(name)[1].lower())
        with open(path + '.tmp', 'wb') as f:
            f.write(picture)
        os.replace(path + '.tmp', path)
        self.st.q('insert or replace into covers (item,sha,src) values (?,?,?)', i, new, mark)
        return True

    def covers_place(self):
        """In all the books. True: Audiobookshelf has to look."""
        return any([self.cover_place(r['id']) for r in self.st.q('select id from items where gone=0 order by id')])
