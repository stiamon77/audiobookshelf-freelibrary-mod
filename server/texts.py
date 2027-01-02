"""Texts of books beside their recordings: fetched when somebody wants to read, or all at once if so chosen.

A text is an edition like a recording: it has a magnet link of its own and is shared under it, though its file lies in the folder
of the recording. A recording and a text do not touch each other's links.

The catalog has them as editions of the format "text". A recording gets the text in its own language; a text in
a language without recordings becomes a card of its own, which can only be read.
"""
import http.client
import logging
import os
import re
import shutil
import threading
import time
import urllib.error
import zipfile
from html import escape

from catalog import TEXTS as FORMATS
from fb2 import fb2_to_epub
from stub import STUB

MAX_TEXT = 500 << 20
AGAIN = 6 * 3600  # a text that could not be fetched by itself is tried again
AGAIN_IN = [float(x) for x in os.environ.get('FL_AGAIN_IN', '900,3600,10800,21600,43200,86400').split(',')]  # seconds until a download that failed is tried again
SOON = 3600  # the same when nobody was found who has it: people come and go
FIND = int(os.environ.get('FL_TEXT_FIND') or 180)  # seconds to look for those who have it
log = logging.getLogger('freelib')

TEXT_TABLES = '''
    create table if not exists texts (item integer primary key, state text not null, asked integer, asked_by text, error text, error_at integer, name text, size integer,
      tries integer not null default 0, again_at integer);
    create trigger if not exists texts_gone after delete on items begin delete from texts where item=old.id; end;
'''


def text_format(path, link=''):
    """The extension by what is inside: a site may answer with a page instead of a book. None: not a text Audiobookshelf can open."""
    with open(path, 'rb') as f:
        head = f.read(4096)
    if head[:4] == b'%PDF':
        return '.pdf'
    if head[60:68] == b'BOOKMOBI':
        return '.azw3' if link.lower().endswith('.azw3') else '.mobi'
    if head[:4] == b'Rar!':
        return '.cbr'
    if head[:4] == b'PK\3\4':
        try:
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                if z.testzip():
                    return None
        except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, ValueError):
            return None
        if 'META-INF/container.xml' in names:
            return '.epub'
        if len([n for n in names if n.lower().endswith('.fb2')]) == 1:
            return '.fb2.zip'
        return '.cbz' if any(n.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')) for n in names) else None
    return '.fb2' if b'<FictionBook' in head else None


def write_note(path, title, author, lang, words):
    """An EPUB of one page. Audiobookshelf only shows a book that has a file; this one says that the text is not here yet."""
    page = ('<?xml version="1.0" encoding="utf-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml"{}><head><title>{}</title></head><body>{}</body></html>')
    title, author = escape(title), escape(author)
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip')
        z.writestr('META-INF/container.xml', '<?xml version="1.0"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr('book.opf', '<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   f'<dc:identifier id="id">free-library</dc:identifier><dc:title>{title}</dc:title><dc:creator>{author}</dc:creator><dc:language>{lang}</dc:language></metadata>'
                   '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="page" href="page.xhtml" media-type="application/xhtml+xml"/></manifest>'
                   '<spine><itemref idref="page"/></spine></package>')
        z.writestr('nav.xhtml', page.format(' xmlns:epub="http://www.idpf.org/2007/ops"', title, f'<nav epub:type="toc"><ol><li><a href="page.xhtml">{title}</a></li></ol></nav>'))
        z.writestr('page.xhtml', page.format('', title, f'<h1>{title}</h1><p>{author}</p><p>{escape(words)}</p>'))


class Texts:
    """Part of the module, see freelib.py"""

    def texts_start(self):
        self.text_wake, self.texts_now = threading.Event(), {}  # {recording: progress}, each in its own thread
        self.text_hold = self.text_gentle = self.text_pause = 0
        self.text_dead = {}  # {torrent: when nobody was found who has it}
        self.text_newer, self.text_tried = set(), {}  # texts that the keeper has changed; when they were looked for
        self.text_wake.set()  # what was asked for before the restart

    def text_of(self, i):
        """The text of a recording, if there is a way to have it"""
        e = self.cat and self.cat.editions.get(i)
        return e.get('text') if e and e.get('text') and (self.text_ways(e) or (self.text_row(i) or {}).get('state') == 'here') else None

    def text_ways(self, e):
        return bool(e['text'] and (e['text']['magnets'] or e['text']['sources'] and self.addons_text()))

    def text_path(self, i):
        t = self.text_row(i)
        return {f"{self.rel(i)}/{t['name']}"} if t and t['name'] else set()

    def text_hashes(self, i):
        return {h.upper() for m in (self.cat.editions[i]['text'] or {}).get('magnets', []) for h in re.findall(r'btih:(\w+)', m['link'])}

    def only_text(self, i):
        e = self.cat and self.cat.editions.get(i)
        return bool(e) and e.get('kind') == 'text'

    def text_row(self, i):
        return next(iter(self.st.q('select * from texts where item=?', i)), None)

    def put_note(self, i):
        e, tr = self.cat.editions[i], self.tr()
        path = os.path.join(self.dir(i), 'book.epub')
        write_note(path + '.tmp', e['book']['title'], ', '.join(self.cat.people[a] for a in e['book']['authors']), self.language(), tr['text_away'])
        os.replace(path + '.tmp', path)

    def take_texts(self):
        """The library was made for audio only by the versions before 0.12: then Audiobookshelf does not open texts."""
        lib = self.st.get('library_id')
        x = self.api('GET', f'/api/libraries/{lib}')
        if (x.get('library') or x)['settings'].get('audiobooksOnly'):
            self.api('PATCH', f'/api/libraries/{lib}', {'settings': {'audiobooksOnly': False}})
            log.info('the library takes texts now')
            return True
        return False

    # ---------- what is wanted ----------
    def texts_waiting(self):
        """[recording], those somebody waits for come first"""
        if not self.cat:
            return []
        rows = {r['item']: r for r in self.st.q('select * from texts')}
        newer = [i for i in self.text_newer if rows.get(i, {}).get('state') == 'here' and self.text_of(i)]
        asked = sorted((r['asked'], i) for i, r in rows.items() if r['state'] == 'asked' and self.text_of(i))
        out = [i for _, i in asked] + [i for i, r in rows.items() if r['state'] == 'failed' and (r['again_at'] or 1e12) <= time.time() and self.text_of(i)] + newer
        if self.st.get('download')['texts'] and self.free() > self.floor():
            now = time.time()
            again = lambda r: r['state'] == 'failed' and (r['error_at'] or 0) < now - (SOON if r['error'] in ('nobody_shares', 'nobody_answers') else AGAIN)  # noqa: E731
            out += [r['id'] for r in self.st.q('select id from items where gone=0 and abs_id is not null order by id')
                    if self.text_of(r['id']) and (r['id'] not in rows or again(rows[r['id']]))]
        elif self.keeper():  # the folder of a book is not whole without its text
            out += [r['id'] for r in self.st.q("select id from items where state='audio' and gone=0 and abs_id is not null order by id") if r['id'] not in rows and self.text_of(r['id'])]
        return self.text_once(out)

    def text_once(self, items):
        """Recordings of one book have one text: it is fetched for the first of them, the others copy it then"""
        seen = {}
        for i in items:
            if i in self.cat.editions:
                seen.setdefault(self.cat.editions[i]['text']['id'], i)
        return list(seen.values())

    @property
    def text_now(self):
        """For the add-ons made before 0.13.2, when texts went one by one: the text of this thread, or any"""
        now = getattr(self.mine, 'now', None)
        every = list(self.texts_now.values())
        return now if any(now is x for x in every) else every[0] if every else None

    def text_busy(self):
        """The torrents of the texts that are being downloaded"""
        return set().union(*(x['hashes'] for x in list(self.texts_now.values())))

    def texts_loop(self):
        while not self.stopping:
            self.text_wake.wait(30)
            self.text_wake.clear()
            try:
                while not self.stopping and not self.paused and self.cat and self.st.get('key') and self.st.get('library_id') and self.st.get('path') and self.supported() and time.time() > self.text_pause:
                    i = self.next_text() if len(self.texts_now) < self.st.get('p2p')['at_once'] else None
                    if i is None:
                        if not self.texts_now:
                            break
                        self.text_wake.wait(5)  # one that has ended says so
                        self.text_wake.clear()
                        continue
                    t = self.text_of(i)
                    self.texts_now[i] = dict(id=i, done=0, total=t['size'] or 0, speed=0, peers=0, source='p2p', room=False, cancel=False, hashes=self.text_hashes(i), site=not t['magnets'])
                    threading.Thread(target=self.text_thread, args=(i,), daemon=True, name=f'text-{i}').start()
            except Exception as x:
                log.warning('texts: %s', x, exc_info=not isinstance(x, (self.Fail, OSError)))
                time.sleep(20)

    def next_text(self):
        asked = {r['item'] for r in self.st.q("select item from texts where state='asked'")}
        now = list(self.texts_now.values())
        busy = self.text_busy().union(*(self.torrents_of(i) for i in list(self.loading) if i in self.cat.editions))
        taken = {(self.text_of(x['id']) or {}).get('id') for x in now}
        for i in self.texts_waiting():
            t = self.text_of(i)
            if not t or i in self.loading or i in self.texts_now or t['id'] in taken or self.text_hashes(i) & busy:  # it comes with the sound, or after another text of the same torrent
                continue
            if not t['magnets'] and (any(x['site'] for x in now) or time.time() < self.text_gentle and i not in asked):
                continue  # from a site: one at a time and not in a row
            if time.time() < self.text_hold and i not in asked:  # a site asked to wait; a person who presses the button is not kept waiting by it
                continue
            return i
        return None

    def text_thread(self, i):
        self.mine.now = self.texts_now[i]
        try:
            if not self.load_text(i):
                self.text_pause = time.time() + 30
        finally:
            if self.mine.now['site']:
                self.text_gentle = time.time() + 3
            self.texts_now.pop(i, None)
            self.text_wake.set()

    def text_old(self, i):
        """Is it another file than the link of the keeper has?"""
        t, hashes = self.text_of(i), None
        own = {h.upper() for m in (t or {}).get('magnets', []) if m['own'] for h in re.findall(r'btih:(\w+)', m['link'])}
        if own and self.p2p and not own & self.p2p.of(i):
            hashes = self.own_link(i, own, text=True)[0]  # the same file is shared under the link at once
        return bool(hashes) and hashes not in own

    def better_texts(self):
        now = time.time()
        for r in self.st.q("select item from texts where state='here'"):
            i = r['item']
            if i in self.cat.editions and self.text_tried.get(i, 0) < now and self.text_old(i):
                self.text_tried[i] = now + AGAIN
                self.text_newer.add(i)
                self.text_wake.set()

    # ---------- one text ----------
    def load_text(self, i):
        """False: Audiobookshelf is not answering, later"""
        tmp = os.path.join(self.st.get('path'), '.free-library', f'{i}-text')
        try:
            self.ready(i)
            shutil.rmtree(tmp, ignore_errors=True)
            os.makedirs(tmp)
            path, kind, how, share = self.fetch_text(i, tmp)
            self.place_text(i, path, kind, share)
            log.info('%s: text, %s', i, how)
        except self.Fail as x:
            log.warning('%s: text: %s', i, x)
            if i in self.text_newer:  # the one that is here stays
                return True
            self.text_failed(i, x.code)
        except InterruptedError:
            if not (self.stopping or self.paused):
                self.st.q("delete from texts where item=? and state='asked'", i)
        except (urllib.error.URLError, ConnectionError, TimeoutError, http.client.HTTPException) as x:
            log.info('%s: text: Audiobookshelf is not answering (%s)', i, x)
            self.settle_at = min(self.settle_at, time.time() + 60)
            return False
        except Exception:
            log.exception('%s: text', i)
            if i not in self.text_newer:
                self.text_failed(i, 'internal')
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            self.text_newer.discard(i)
        return True

    def text_failed(self, i, code):
        """As with the sound, see failed(): what somebody asked for is tried again by itself."""
        r, now = self.text_row(i) or {}, int(time.time())
        n = r.get('tries') or 0
        again = now + AGAIN_IN[min(n, len(AGAIN_IN) - 1)] if (r.get('state') == 'asked' or r.get('again_at')) and code not in ('no_source', 'text_wrong') and n < len(AGAIN_IN) + 10 else None
        self.st.q("insert or replace into texts (item,state,error,error_at,tries,again_at,asked_by) select id,'failed',?,?,?,?,? from items where id=?", code, now, n + 1, again, r.get('asked_by'), i)

    def fetch_text(self, i, tmp):
        """(file, format, where from, how to share it): from another folder here, by the links, then from an add-on"""
        t = self.text_of(i)
        if self.free() < (1 << 28) + (t['size'] or 0):
            raise self.Fail('low_space')
        for r in self.st.q("select item,name from texts where state='here' and item<>?", i):  # another recording has it already
            path = os.path.join(self.dir(r['item']), r['name'])
            if (self.text_of(r['item']) or {}).get('id') == t['id'] and os.path.isfile(path) and not self.text_old(r['item']):
                shutil.copyfile(path, os.path.join(tmp, 'text'))
                return os.path.join(tmp, 'text'), os.path.splitext(path)[1], 'copied', None
        why = None
        newer = i in self.text_newer
        if t['magnets'] and self.p2p:
            from p2p import NoFiles, NoPeers
            asked, now = (self.text_row(i) or {}).get('state') == 'asked', self.mine.now
            for n, m in enumerate(m for m in t['magnets'] if m['own'] or not newer):
                h = (re.findall(r'btih:(\w+)', m['link']) or [''])[0].upper()
                if not asked and self.text_dead.get(h, 0) > time.time() - SOON:  # another text of this torrent has just waited in vain
                    why = why or self.Fail('nobody_shares')
                    continue
                try:
                    files, torrent, numbers, edges = self.p2p.fetch(
                        m['link'], {t['name']: t['size']} if m['own'] and t['name'] and t['size'] else 'text', os.path.join(tmp, f't{n}'),
                        lambda d, speed, peers, total: now.update(done=d, total=total, speed=speed, peers=peers), self.quit, wait=90, find=FIND, limit=MAX_TEXT)
                except InterruptedError:  # it is an OSError too
                    raise
                except (NoPeers, NoFiles, OSError) as x:
                    log.info('%s: text by link %d: %s %s', i, n + 1, type(x).__name__, '(addresses %s, DHT nodes %s)' % x.args if isinstance(x, NoPeers) and len(x.args) == 2 else x)
                    if isinstance(x, NoPeers):
                        self.text_dead[h] = time.time()
                    why = why or self.Fail('text_wrong' if isinstance(x, NoFiles) else 'nobody_answers' if isinstance(x, NoPeers) and x.args and x.args[0] else 'nobody_shares')
                    continue
                self.text_dead.pop(h, None)
                got = self.text_among(files)
                if got:
                    name, file, path = got
                    return path, os.path.splitext(file)[1], 'our link' if m['own'] else 'public link', (torrent, numbers[name], edges) if name else None
                why = self.Fail('text_wrong')
        for a in self.addons_text() if t['sources'] and not newer else []:
            try:
                path = a.text(i, t, tmp)
                if path:
                    return path, text_format(path, path), 'add-on', None
            except self.Fail as x:
                why = x
        raise why or self.Fail('no_source')

    def text_among(self, files):
        """The text of the book among the files of a torrent, {name: path} -> (name, name for us, path) or None. Name None: not as it was there."""
        for kind in ('.epub', '.fb2', '.fb2.zip', '.mobi', '.azw3', '.pdf', '.cbz', '.cbr'):
            some = [n for n in files if n.lower().endswith(kind)]
            if len(some) != 1:  # several: a collection or booklets, which of them is the book is not known
                continue
            path = files[some[0]]
            found = text_format(path, some[0])
            if found and found.startswith('.fb2'):
                fb2_to_epub(path, path + '.epub')
                return None, 'book.epub', path + '.epub'
            if found:
                return some[0], 'book' + found, path
        return None

    def place_text(self, i, path, kind, share=None):
        with self.busy:
            row, d = self.st.q('select abs_id from items where id=?', i), self.dir(i)
            if self.quit() or not row or not os.path.isdir(d):
                raise InterruptedError
            name, size = 'book' + kind, os.path.getsize(path)
            try:
                self.text_unshare(i)
                self.aside(i, [n for n in ('book' + k for k in FORMATS) if n != name])
                os.replace(path, os.path.join(d, name))
                self.st.q("insert or replace into texts (item,state,name,size) values (?,'here',?,?)", i, name, size)
                self.scan_text(i, row[0]['abs_id'])
                if share:
                    self.p2p.library = self.st.get('path')
                    self.p2p.add(i, share[0], {share[1]: f'{self.rel(i)}/{name}'}, share[2])
            finally:
                shutil.rmtree(self.aside(i), ignore_errors=True)

    def text_unshare(self, i):
        """The file is about to be changed or removed; the sound of the book stays shared."""
        if self.p2p:
            self.count_uploads()
            self.p2p.keep(i, {f"{self.rel(i)}/{f['name']}" for f in self.st.q('select name from files where item=?', i)})

    def scan_text(self, i, abs_id):
        """Audiobookshelf must know the text; if its library is for audio only, that is changed first."""
        for last in (False, True):
            self.api('POST', f'/api/items/{abs_id}/scan', timeout=600)
            if self.api('GET', f'/api/items/{abs_id}?expanded=1')['media'].get('ebookFile'):
                return
            if not last and not self.take_texts():
                break
        self.drop_text(i)
        raise self.Fail('text_refused')

    def heirs(self, was, take):
        """A book that had only its text has got a recording, or the recording has left the catalog and the text stays. For the listener
        it is one book: the card, the place in the text, the ratings and the playlists must stay.
        was: {item that is gone: [number of its text, its kind]}. {item of before: item of now}"""
        ways, out = {}, {}
        for n in sorted(take):
            if t := self.cat.editions[n].get('text'):
                ways.setdefault(t['id'], []).append(n)
        for r in self.st.q("select id from items where state in ('stub','text') and abs_id is not null"):
            i = r['id']
            text, kind = was.get(i, (None, None)) if i not in self.loading else (None, None)
            n = next((n for n in ways.get(text, []) if n not in out.values() and self.cat.editions[n]['kind'] != kind), None)
            if n and (os.path.isdir(self.dir(i)) or os.path.isdir(self.dir(n))):
                out[i] = n
        return out

    def pass_on(self, i, n, tr, voice):
        """The folder gets the name of the new item, and Audiobookshelf knows it again by its number on the disk. Call it with `busy` held, then scan."""
        d = self.dir(n)
        if os.path.isdir(self.dir(i)):  # else it has its new name already, and this was broken off right after that
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.rmtree(d, ignore_errors=True)
            if self.p2p:
                self.count_uploads()
                self.p2p.rename(i, n, self.rel(i), self.rel(n), lambda: os.rename(self.dir(i), d))
                self.counted.pop(i, None)
            else:
                os.rename(self.dir(i), d)
        with self.st.lock:
            self.st.q("update items set id=?,state=?,gone=0,asked=null,asked_by=null,night=0,evicted=0,error=null,error_at=null where id=?", n, 'text' if self.only_text(n) else 'stub', i)
            for table in ('texts', 'covers', 'wish_items', 'mains'):
                self.st.q(f'update or replace {table} set item=? where item=?', n, i)
        here = (self.text_row(n) or {}).get('state') == 'here'
        if not (here and self.only_text(n)):
            self.put_stub(n, voice)
        self.write_meta(n, tr)
        self.cover_place(n)
        for name in ([STUB] if self.only_text(n) else []) + ([] if here or self.only_text(n) else ['book.epub']):  # the stand-in of the other kind. Last: a file made after it could get its number on the disk, and Audiobookshelf would take one for the other
            if os.path.exists(os.path.join(d, name)):
                os.remove(os.path.join(d, name))
        log.info('%s: goes on as %s (%s)', i, n, self.cat.editions[n]['kind'])

    def drop_text(self, i):
        """Without the text. Call it with `busy` held, then scan."""
        row = self.text_row(i)
        if row and row['name']:
            self.text_unshare(i)
            self.aside(i, [row['name']])
        self.st.q('delete from texts where item=?', i)
        if self.only_text(i):
            self.put_note(i)

    def settle_texts(self, known):
        """The same question as in settle(): is it on the disk, does Audiobookshelf know it? known: {abs item: format of its text}"""
        here = {r['item']: r for r in self.st.q("select * from texts where state='here'")}
        for r in self.st.q('select id,abs_id from items where abs_id is not null order by id'):
            i, t = r['id'], here.get(r['id'])
            if r['abs_id'] not in known or not t and not self.only_text(i) or i in self.texts_now:
                continue
            path = os.path.join(self.dir(i), t['name'] if t else 'book.epub')
            whole = os.path.isfile(path) and (not t or os.path.getsize(path) == t['size'])
            if whole and known[r['abs_id']]:
                continue
            with self.busy:
                log.info('%s: putting the text in order (file: %s, in Audiobookshelf: %s)', i, whole, known[r['abs_id']])
                try:
                    if not whole:
                        os.makedirs(self.dir(i), exist_ok=True)
                        if not os.path.exists(os.path.join(self.dir(i), 'metadata.json')):
                            self.write_meta(i, self.tr())
                        self.drop_text(i)
                        self.api('POST', f"/api/items/{r['abs_id']}/scan", timeout=600)
                    else:
                        self.scan_text(i, r['abs_id'])
                except self.Fail as x:
                    log.warning('%s: text: %s', i, x)
                finally:
                    shutil.rmtree(self.aside(i), ignore_errors=True)

    # ---------- for the listeners ----------
    def text_state(self, i, row=None):
        if i in self.texts_now:
            return 'loading'
        row = row or self.text_row(i)
        return {'here': 'here', 'asked': 'queued'}.get(row['state'] if row else None, 'away')

    def text_info(self, me, i, e):
        """What the button "Read" needs. cards: all cards with this very text, to go on where the reading was begun."""
        t = e.get('text')
        if not t or not self.text_of(i):  # a text that no link leads to is not offered: it would wait for ever
            return None
        row, hidden = self.text_row(i), self.hidden_for(me)
        now = next((x for n, x in list(self.texts_now.items()) if self.text_of(n) is t), None)
        ids = {r['id']: r['abs_id'] for r in self.st.q('select id,abs_id from items where abs_id is not null')}
        formats = {r['item']: os.path.splitext(r['name'])[1][1:] for r in self.st.q("select item,name from texts where state='here'")}
        same = [dict(item=ids[x], state=self.text_state(x), format=formats.get(x)) for x, y in self.cat.editions.items() if x in ids and x not in hidden and (y.get('text') or {}).get('id') == t['id']]
        return dict(state=self.text_state(i, row), size=row['size'] if row and row['state'] == 'here' else t['size'], pages=t['pages'],
                    percent=min(99, int(100 * now['done'] / now['total'])) if now and now['total'] else 0,
                    error=row['error'] if row and row['state'] == 'failed' and (row['error_at'] or 0) > time.time() - 600 else None, can_load=self.may_download(me), can_remove=self.may_remove(me), cards=same)

    def text_command(self, me, x):
        """load, cancel or remove the text of one book"""
        i, e = self.item(me, x['item'])
        if x['do'] == 'load':
            if not self.may_download(me):
                raise self.Fail('forbidden')
            if not self.text_of(i):
                raise self.Fail('no_source')
            if self.text_state(i) == 'away':
                self.st.q("insert or replace into texts (item,state,asked,asked_by) select id,'asked',?,? from items where id=?", int(time.time()), me['id'], i)
                self.text_wake.set()
        elif x['do'] == 'cancel':
            row = self.text_row(i)
            if row and row['state'] == 'asked' and self.may_cancel(me, row['asked_by']):
                self.st.q("delete from texts where item=? and state='asked'", i)
                if now := self.texts_now.get(i):
                    now['cancel'] = True
        elif x['do'] == 'remove':
            if not self.may_remove(me):
                raise self.Fail('forbidden')
            row = self.text_row(i)
            if row and row['state'] == 'here':
                if not self.busy.acquire(timeout=20):
                    raise self.Fail('busy')
                try:
                    self.drop_text(i)
                    self.api('POST', f"/api/items/{self.st.q('select abs_id from items where id=?', i)[0]['abs_id']}/scan", timeout=600)
                finally:
                    shutil.rmtree(self.aside(i), ignore_errors=True)
                    self.busy.release()
        else:
            raise self.Fail('internal')
        return self.about(me, x['item'], x.get('lang'))

    def texts_moving(self):
        """For the monitor: (those that are being downloaded, that wait, that have failed)"""
        asked = {r['item']: r['abs_id'] for r in self.st.q("select t.item,i.abs_id from texts t join items i on i.id=t.item where t.state='asked'")}
        now = [x for i, x in sorted(self.texts_now.items()) if self.cat and i in self.cat.editions]
        taken = {(self.cat.editions[x['id']]['text'] or {}).get('id') for x in now}
        busy = self.text_busy()
        row = lambda i, state, **x: dict(id=i, kind='text', item=asked.get(i), title=self.cat.editions[i]['book']['title'], who='', state=state, **x)  # noqa: E731
        waiting = [i for i in self.texts_waiting() if i not in self.loading and self.cat.editions[i]['text']['id'] not in taken] if self.cat else []
        failed = [r for r in self.st.q("select item,error,again_at from texts where state='failed' order by error_at desc limit 200") if self.cat and r['item'] in self.cat.editions and self.text_of(r['item'])]
        failed = {r['item']: (r['error'], r['again_at']) for r in reversed(failed)}
        once = [i for i in self.text_once(reversed(failed)) if self.cat.editions[i]['text']['id'] not in taken] if failed else []
        return ([row(x['id'], 'loading', **self.now(x)) for x in now], [row(i, 'queued', size=self.cat.editions[i]['text']['size'] or 0, same=bool(self.text_hashes(i) & busy)) for i in waiting], [row(i, 'failed', error=failed[i][0], again=failed[i][1]) for i in once])

    def texts_count(self):
        """For the settings page"""
        have = {r['id'] for r in self.st.q('select id from items where gone=0')}
        rows = {r['state']: r['n'] for r in self.st.q('select state,count(*) n from texts group by state')}
        return dict(total=len([i for i in have if self.text_of(i)]), here=rows.get('here', 0), failed=rows.get('failed', 0))
