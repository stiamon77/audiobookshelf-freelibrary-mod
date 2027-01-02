"""Portraits and descriptions of the authors. Audiobookshelf makes an author out of a name and knows nothing else about him, the catalog does.

Only people who wrote the books (role_id 1) are looked at. What an administrator has written, chosen or deleted stays his."""
import hashlib
import html
import http.client
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.error

AUTHOR = 1  # role_id in book_people
PAGE = 200
EVERY = float(os.environ.get('FL_PEOPLE_EVERY', 3600))
PICTURES = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp'}
PEOPLE_TABLE = '''
    create table if not exists authors (person integer primary key, abs_id text,
      bio text, bio_mine integer not null default 1,       -- sums of what was asked for and of what was kept; 0: somebody has changed it, leave it alone
      face text, face_mine integer not null default 1,     -- which picture was given
      seen integer);                                       -- updatedAt of Audiobookshelf after that
'''
# marks of forums: those with a value ([autor=5]…[/autor]) and these
MARKS = 'p|b|i|u|s|h[1-6]|url|email|img|list|q|quote|center|left|right|size|color|font|sup|sub|spoiler|code'
log = logging.getLogger('people')


def markup(text):
    """What is in the base -> the few tags Audiobookshelf allows"""
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n').strip()
    if re.search(r'</?(p|br|b|i|em|strong|ul|a)\b[^>]*>', text, re.I):  # it is made already
        return text
    text = html.escape(text, quote=False)
    text = re.sub(r'\[img[^\]\n]*\].*?\[/img\]', '', text, flags=re.I | re.S)
    text = re.sub(r'\[h[1-6]\](.*?)\[/h[1-6]\]', lambda m: f'\n\n<strong>{m[1].strip()}</strong>\n\n', text, flags=re.I | re.S)
    text = re.sub(r'\[/?p\]', '\n\n', text, flags=re.I)
    text = re.sub(r'\s*\[\*\]\s*', '\n• ', text)
    for tag, html_ in ('b', 'strong'), ('i', 'em'):  # the page knows only these two
        text = re.sub(rf'\[{tag}\](\s*)(.*?)(\s*)\[/{tag}\]', lambda m, x=html_: f'{m[1]}<{x}>{m[2]}</{x}>{m[3]}' if m[2] else '', text, flags=re.I | re.S)
    text = re.sub(rf'\[/[a-z]+\]|\[[a-z]+=[^\]\n]*\]|\[({MARKS})\]', '', text, flags=re.I)
    parts = [re.sub(r'[ \t]+', ' ', re.sub(r'\n\s*', '<br>', x.strip())) for x in re.split(r'\n\s*\n', text)]
    return ''.join(f'<p>{x}</p>' for x in parts if x)


def plain(text):
    """For comparing: Audiobookshelf writes the same thing a little differently (<br /> for <br>)"""
    return hashlib.sha1(re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]*>', ' ', text or ''))).strip().encode()).hexdigest() if text else None


class People:
    """A part of Module"""

    def people_start(self):
        self.people_wake, self.people_faces, self.people_key = threading.Event(), {}, secrets.token_urlsafe(24)

    def people_loop(self):
        last = 0
        while not self.stopping:
            self.people_wake.wait(20)
            if not self.cat or not self.st.get('library_id') or self.job_due() or self.library_missing or not self.people_wake.is_set() and time.time() - last < EVERY:
                continue
            self.people_wake.clear()
            try:
                self.people_pass()
            except InterruptedError:  # the cards come first
                self.people_wake.set()
                time.sleep(5)
                continue
            except (OSError, http.client.HTTPException, ValueError, KeyError, sqlite3.Error) as x:
                log.warning('authors: %r', x)
            except Exception:
                log.exception('authors')
            last = time.time()

    def people_read(self, ids):
        """{person: (description, picture in the catalog)}"""
        db = sqlite3.connect(f"file:{self.file('catalog.sqlite')}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        try:
            have = {r['name'] for r in db.execute('pragma table_info(people)')}
            tables = {r['name'] for r in db.execute("select name from sqlite_master where type='table'")}
            marks = ','.join('?' * len(ids))
            out = {r['id']: (r['bio'], r['portrait']) for r in db.execute(f"select id,{'bio' if 'bio' in have else 'null'} bio,{'portrait' if 'portrait' in have else 'null'} portrait from people where id in ({marks})", ids)}
            if {'images', 'entity_images'} <= tables:
                for r in db.execute(f"select e.entity_id p,i.file_path f from entity_images e join images i on i.id=e.image_id where e.entity_type='person' and e.entity_id in ({marks}) order by e.sort_order desc,e.id desc", ids):
                    out[r['p']] = (out.get(r['p'], (None,))[0], r['f'])
            return out
        finally:
            db.close()

    def people_ours(self):
        """{name as in Audiobookshelf: person}, for the authors of the books that are in the library. Of namesakes the one with more books."""
        db = sqlite3.connect(f"file:{self.file('catalog.sqlite')}?mode=ro", uri=True)
        try:
            wrote = {}
            for b, p in db.execute('select book_id,person_id from book_people where role_id=?', (AUTHOR,)):
                wrote.setdefault(b, []).append(p)
        finally:
            db.close()
        cat, books = self.cat, {}
        placed = {cat.editions[r['id']]['book']['id'] for r in self.st.q('select id from items where gone=0 and abs_id is not null') if r['id'] in cat.editions}
        for b in placed:
            for p in wrote.get(b, ()):
                books[p] = books.get(p, 0) + 1
        out = {}
        for p in sorted(books, key=lambda p: (books[p], -p)):
            if cat.people.get(p):
                out[cat.people[p].strip().lower()] = p
        return out

    def people_pass(self):
        self.people_refused = 0  # pictures in a row that Audiobookshelf did not want to take
        ours, known = self.people_ours(), {r['abs_id']: r for r in self.st.q('select * from authors')}
        lib, page, seen, done, gone = self.st.get('library_id'), 0, set(), [0, 0], []
        while True:
            x = self.patient('GET', f'/api/libraries/{lib}/authors?limit={PAGE}&page={page}&sort=addedAt')
            rows = x['results']
            mine = {a['id']: ours[n] for a in rows if (n := (a['name'] or '').strip().lower()) in ours}
            about = self.people_read(list(mine.values())) if mine else {}
            for a in rows:
                if self.stopping or self.job_due():
                    raise InterruptedError
                seen.add(a['id'])
                r = known.get(a['id'])
                if a['id'] in mine:
                    for k, did in enumerate(self.person_tend(a, mine[a['id']], r, *about.get(mine[a['id']], (None, None)))):
                        done[k] += did
                elif r and not a['numBooks'] and r['bio_mine'] and r['face_mine'] and a['updatedAt'] == r['seen']:
                    gone.append(a['id'])  # with a description Audiobookshelf keeps an author who has no books any more
            page += 1
            if len(rows) < PAGE:
                break
        for i in gone:
            self.patient('DELETE', f'/api/authors/{i}')
        for i in set(known) - seen | set(gone):
            self.st.q('delete from authors where abs_id=?', i)
        if any(done) or gone:
            log.info('authors: %d descriptions, %d portraits, %d without books removed', *done, len(gone))

    def person_tend(self, a, person, r, bio, face):
        """(description written, portrait given)"""
        text, new = markup(bio) if bio else '', False
        if not r or r['person'] != person:
            self.st.q('delete from authors where abs_id=?', a['id'])
            new = True
            # what was there before the module knew him is somebody's
            r = dict(person=person, abs_id=a['id'], bio=None, bio_mine=int(not a['description'] or plain(a['description']) == plain(text)), face=None, face_mine=int(not a['imagePath']), seen=a['updatedAt'])
        elif a['updatedAt'] != r['seen']:
            if r['bio_mine'] and plain(a['description']) not in ((r['bio'] or ' ').split(' ')[1] or None, plain(text)):
                r['bio_mine'] = 0
            elif r['face_mine'] and r['face'] != '?' and (r['face'] or a['imagePath']):  # not the words, then the picture: another one or none
                r['face_mine'] = 0
            r['seen'] = a['updatedAt']
        wrote, gave = False, False

        def keep():
            self.st.q('insert or replace into authors (person,abs_id,bio,bio_mine,face,face_mine,seen) values (?,?,?,?,?,?,?)', *(r[k] for k in ('person', 'abs_id', 'bio', 'bio_mine', 'face', 'face_mine', 'seen')))
        before = dict(r)
        try:
            if r['bio_mine'] and text and plain(text) != (r['bio'] or '').split(' ')[0]:
                x = self.patient('PATCH', f"/api/authors/{a['id']}", {'description': text})['author']
                r.update(bio=f"{plain(text)} {plain(x['description']) or ''}", seen=x['updatedAt'])
                wrote = True
            if r['face_mine'] and self.people_refused < 3 and (found := self.cover_find(face)) and os.path.splitext(face)[1].lower() in PICTURES:
                # where it lies is looked at every time, the picture itself is read only when that has changed
                place, (sum_, was) = f'{face} {os.path.basename(found[0])} {found[1]} {found[2]}', ((r['face'] or '') + ' ').split(' ', 1)
                if place != was.strip():
                    with open(found[0], 'rb') as f:
                        f.seek(found[1])
                        sum_, was = hashlib.sha1(f.read(found[2])).hexdigest(), sum_
                mark = f'{sum_} {place}'
                if mark != r['face'] and sum_ == was:
                    r['face'] = mark
                if mark != r['face']:
                    self.people_faces[person] = (face, found)
                    r['face'] = '?'  # if this is cut off, what is there is ours
                    keep()
                    try:
                        x = self.patient('POST', f"/api/authors/{a['id']}/image", {'url': self.people_url(person, face)})['author']
                        self.people_refused = 0
                    except urllib.error.HTTPError as x:
                        if x.code == 400:  # it may not go to addresses of its own machine: the page of the module is of an older version
                            self.people_refused += 1
                        raise
                    finally:
                        self.people_faces.pop(person, None)
                    r.update(face=mark, seen=x['updatedAt'])
                    gave = True
        except urllib.error.HTTPError as x:  # he may have been deleted a moment ago
            log.warning('author %s: %s', a['name'], x)
        if r != before or new:
            keep()
        return wrote, gave

    def people_url(self, person, face):
        """Audiobookshelf takes a picture of an author only by address. This one works for a moment and for it alone, the page of the module lets it through."""
        ext = os.path.splitext(face)[1].lower()
        return f"http://127.0.0.1:{self.cfg.port}/picture/{self.people_key}/{person}{'.png' if ext == '.png' else '.jpg'}"

    def people_picture(self, path):
        """(type, bytes) for /picture/…, or None"""
        m = re.fullmatch(r'/picture/([\w-]+)/(\d+)\.(?:jpg|png)', path)
        if not m or not secrets.compare_digest(m[1], self.people_key) or not (x := self.people_faces.get(int(m[2]))):
            return None
        face, (file, at, size) = x
        with open(file, 'rb') as f:
            f.seek(at)
            return PICTURES[os.path.splitext(face)[1].lower()], f.read(size)
