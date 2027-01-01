"""Books that people put into the library themselves, through the upload form or right into the folder.

Audiobookshelf does not watch this folder, because the module changes files there all the time. So the module looks for
such books and asks for a scan. They stay ordinary books of Audiobookshelf: the module neither changes nor shares them.

Ratings, stop lists and the list of recordings work for them too. For that each one gets a number below zero, which no
catalog has, and stands in a table of its own: whatever downloads, shares or deletes files reads only `items` and never
sees it. Authors, narrators, genres and books that the catalog knows are the same ones, told by their names."""
import copy
import json
import logging
import os
import re
import threading
import time
import unicodedata
import zlib

from home import HOME

log = logging.getLogger('freelib')
AUDIO = ('.epub', '.pdf', '.mobi', '.azw3', '.cbz', '.cbr', '.mp3', '.m4b', '.m4a', '.flac', '.opus', '.ogg', '.oga', '.mp4', '.aac', '.wma', '.aiff', '.aif', '.wav', '.webm', '.webma', '.mka', '.awb', '.caf', '.mpeg', '.mpg')
OURS = re.compile(r'\d\d/\d+(/.*)?|\.(free-library|db)(/.*)?')  # 10/1000010 and the module's own folder for downloads


OWN_TABLES = '''
    create table if not exists own (id integer primary key, abs_id text, path text, book integer, data text, stop text not null default '[]', changed integer);
    create table if not exists own_names (kind text, name text, id integer, primary key (kind, name));
    drop view if exists cards;
    create view cards as select id,abs_id,state,gone,stop from items union all select id,abs_id,'own',0,stop from own where abs_id is not null;
'''


def words(text):
    text = unicodedata.normalize('NFKC', str(text or '')).casefold().replace('ё', 'е')
    return re.findall(r'\w+', text)


def person_key(name):
    """'Пушкин, Александр' and 'Александр Пушкин' are one person"""
    return ' '.join(sorted(words(name)))


def title_key(title):
    return ' '.join(words(title))


class Own:
    """Part of Module: uses its state, busy and scan()."""
    own_last = own_thread = None
    own_library = None  # whose cards are in the table
    own_checked = 0
    own_pause = 50
    own_whole = (None, None)  # the catalog and the same with one's own books
    own_lock = threading.RLock()

    @property
    def whole(self):
        """The catalog together with one's own books: for ratings, stop lists and shelves. Downloads and sharing use self.cat."""
        if not self.cat:
            return None
        if self.own_whole[0] is not self.cat:
            self.own_assign()
        return self.own_whole[1]

    def own_number(self):
        n = self.st.get('own_next')
        self.st.set('own_next', n - 1)
        return n

    def own_name(self, kind, name):
        """The number of an author, a narrator or a genre that the catalog does not have"""
        r = self.st.q('select id from own_names where kind=? and name=?', kind, name)
        if r:
            return r[0]['id']
        n = self.own_number()
        self.st.q('insert into own_names values (?,?,?)', kind, name, n)
        return n

    def own_assign(self):
        """Put one's own books into a copy of the catalog."""
        with self.own_lock:
            cat = self.cat
            m = copy.copy(cat)
            m.editions, m.people, m.readers, m.genre_names, m.genre_parent = map(dict, (cat.editions, cat.people, cat.readers, cat.genre_names, cat.genre_parent))
            people, readers = {}, {}
            for names, index in ((cat.people, people), (cat.readers, readers)):
                for i in sorted(names):
                    index.setdefault(person_key(names[i]), i)
            genres, langs = {}, {}
            for i in sorted(cat.genre_names, key=lambda i: (cat.genre_parent[i] != i, i)):
                for name in (cat.genre_names[i], *(t.get('genres', {}).get(cat.genre_names[i]) for t in self.locales.values())):
                    if name:
                        genres.setdefault(title_key(name), i)
            for e in cat.editions.values():
                for name in (e['lang'], e['code'], *(t.get('langs', {}).get(e['code']) for t in self.locales.values())):
                    if name:
                        langs.setdefault(title_key(name), (e['lang'], e['code']))
            books = {}  # title: [(book, seconds)]
            for e in cat.editions.values():
                books.setdefault(title_key(e['book']['title']), []).append((e['book'], e['seconds']))
            taken, moved = set(), []
            for r in self.st.q('select * from own where abs_id is not null order by id desc'):
                d = json.loads(r['data'])

                def person(name, *known):
                    k = person_key(name)
                    return next((x[k] for x in known if k in x), None) or self.own_name('person', k)
                authors = list(dict.fromkeys(person(n, people, readers) for n in d['authors'] if words(n)))
                narrators = {person(n, readers, people): n for n in d['narrators'] if words(n)}
                for n in d['authors']:
                    if words(n):
                        m.people.setdefault(person(n, people, readers), n)
                for i, n in narrators.items():
                    m.readers.setdefault(i, n)
                links = []
                for name in d['genres']:
                    if words(name):
                        i = genres.get(title_key(name)) or self.own_name('genre', title_key(name))
                        m.genre_names.setdefault(i, name)
                        top = m.genre_parent.setdefault(i, i)
                        links.append((top, i if i != top else 0))
                with_sub = {g for g, s in links if s}
                links = [x for x in dict.fromkeys(links) if x[1] or x[0] not in with_sub] or [(0, 0)]

                # the same title and author, and about the same length: another recording of a book that is here already
                def same(b, seconds):
                    return set(authors) & set(b['authors']) and (not seconds or not d['seconds'] or max(seconds, d['seconds']) <= 1.7 * min(seconds, d['seconds']))
                key = title_key(d['title'])
                book = next((b for b, seconds in books.get(key, []) if same(b, seconds)), None) if key else None
                if not book:
                    n = r['book'] if (r['book'] or 0) < 0 and r['book'] not in taken else self.own_number()
                    series = [dict(id=self.series_named(x), name=x, num=None, above=[]) for x in d['series'] if x in cat.series_by_name]
                    book = dict(id=n, title=d['title'], subtitle=None, year=None, description=None, authors=authors, series=series, links=links, ratings={})
                taken.add(book['id'])
                books.setdefault(key, []).append((book, d['seconds']))
                if book['id'] != r['book']:
                    self.st.q('update own set book=? where id=?', book['id'], r['id'])
                    if r['book']:
                        moved.append((r['book'], book['id']))
                lang, code = langs.get(title_key(d['language']), (d['language'], ''))
                m.editions[r['id']] = dict(id=r['id'], book=book, seconds=d['seconds'], own_text=d.get('text'), kind='audio', text=None, kbps=None, lang=lang, code=code, readers=list(d['narrators']), reader_ids=list(narrators),
                                           translators=[], labels=[], files=[dict(size=d['size'])], publisher=None, magnets=[])
            for old, new in moved:  # the title was corrected and the book turned out to be a known one: its ratings go along
                if old < 0 and old not in taken:
                    for table, column, more in (('ratings', 'id', "and kind='book'"), ('stops', 'id', "and kind='book'"), ('mains', 'book', '')):
                        self.st.q(f'update or ignore {table} set {column}=? where {column}=? {more}', new, old)
                        self.st.q(f'delete from {table} where {column}=? {more}', old)
            self.own_whole = cat, m

    def sweep_own(self, path):
        """Audiobookshelf deletes the folder of a book and leaves the empty one of its author. Only empty folders go."""
        for d in {r['path'].split('/')[0] for r in self.st.q('select path from own')} - {'', '.', '..'}:
            for at, _, _ in os.walk(os.path.join(path, d), topdown=False):
                try:
                    os.rmdir(at)
                except OSError:  # it has something in it
                    pass

    def keep_own_folder(self, path):
        """The library was deleted and only books that people have put here themselves are left: the folder can be used again."""
        ours = {r['path'].split('/')[0] for r in self.st.q('select path from own')}
        if ours and os.path.isdir(path) and not set(os.listdir(path)) - ours - {HOME}:
            os.makedirs(os.path.join(path, '.free-library'), exist_ok=True)

    def own_details(self, ids):
        """{card: what the module needs to know of it}"""
        out, ours = {}, {x['tag'] for x in self.st.get('stop_tags').values()}
        for n in range(0, len(ids), 50):
            for x in self.api('POST', '/api/items/batch/get', {'libraryItemIds': ids[n:n + 50]}, timeout=120)['libraryItems']:
                b, f = x['media'], x['media']['metadata']
                out[x['id']] = dict(path=x['relPath'].replace('\\', '/'), stop=json.dumps(sorted(t for t in b.get('tags') or [] if t in ours), ensure_ascii=False), data=json.dumps(dict(
                    title=f.get('title') or '', authors=[a['name'] for a in f.get('authors') or []], narrators=f.get('narrators') or [], genres=f.get('genres') or [],
                    series=[s['name'] for s in f.get('series') or []], text=bool(b.get('ebookFile')), language=f.get('language') or '',
                    seconds=round(b.get('duration') or sum(a.get('duration') or 0 for a in b.get('audioFiles') or [] if not a.get('exclude'))), size=x.get('size') or 0), ensure_ascii=False))
        return out

    def own_refresh(self, whole=True):
        """Read the cards of one's own books again; whole: all of them, otherwise those that are new or were edited."""
        lib = self.st.get('library_id')
        rows = {r['abs_id']: r for r in self.st.q('select * from own where abs_id is not null')}
        start = time.time()
        found = {i['id']: i['updatedAt'] for i in self.api('GET', f'/api/libraries/{lib}/items?limit=0&minified=1', timeout=600)['results']
                 if not OURS.fullmatch(i['relPath'].replace('\\', '/'))}
        now, changed = self.own_details([i for i, at in found.items() if whole or i not in rows or rows[i]['changed'] != at]), False
        for i in now:
            now[i]['changed'] = found[i]
        with self.own_lock:
            for i in rows:
                if i not in found:  # the card is gone; the number is kept, for the library may be made anew from the same folder
                    self.st.q('update own set abs_id=null where id=?', rows[i]['id'])
                    changed = True
            for i, x in now.items():
                r = rows.get(i) or next(iter(self.st.q('select * from own where abs_id is null and path=?', x['path'])), None)
                if not r:
                    self.st.q('insert into own (id,abs_id,path,data,stop,changed) values (?,?,?,?,?,?)', self.own_number(), i, x['path'], x['data'], x['stop'], x['changed'])
                elif r['abs_id'] != i or r['path'] != x['path'] or r['data'] != x['data']:
                    self.st.q('update own set abs_id=?,path=?,data=?,stop=? where id=?', i, x['path'], x['data'], x['stop'] if r['abs_id'] != i else r['stop'], r['id'])
                else:
                    self.st.q('update own set changed=? where id=?', x['changed'], r['id'])
                    continue
                self.st.q('update own set changed=? where abs_id=?', x['changed'], i)
                changed = True
            if changed and self.cat:
                self.own_assign()
        if changed:
            self.shelves.clear()
            self.due.set()  # stop lists may hide them, or no longer
        self.own_library, self.own_checked, self.own_pause = lib, time.time(), max(50, 30 * (time.time() - start))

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
        if self.own_library != self.st.get('library_id'):
            self.own_refresh()
        elif self.own_checked < time.time() - self.own_pause and self.st.q('select 1 from own where abs_id is not null limit 1'):  # somebody may have edited a card
            self.own_refresh(whole=False)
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
                self.own_refresh()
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
