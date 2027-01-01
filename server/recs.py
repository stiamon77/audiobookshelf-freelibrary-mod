"""What to take next: books similar to a book, a shelf picked for the listener, and new books that concern him.

Everything is counted on this server, from the catalog and from what the listener has heard and rated.
Nothing is asked from outside, and nobody else sees it.
"""
import hashlib
import logging
import math
import sqlite3
import threading
import time
import urllib.error

log = logging.getLogger('freelib')
NEWS_TABLE = 'create table if not exists news (id integer primary key, voice integer not null, at integer not null);'
DAY = 86400
NEWS_DAYS = 60
# how much a trait says about a book: what happens in it says more than for whom it is written
KINDS = {'plot': 1.0, 'mood': .8, 'place': .6, 'time': .5, 'age': .3}
ENOUGH, ENOUGH_GENRE = .3, .19  # books less alike than this are not called similar; the second where only the genre is known
NEWS, NEWS_GENRE = .49, .37  # the same for a new book to be told about
HEAVY = ('audioFiles', 'chapters', 'ebookFile', 'tracks', 'libraryItemId', 'missingParts')


class Likeness:
    """How much the books of the library are alike. Made once for a state of the library, then only read."""

    def __init__(self, whole, books, path):
        self.books = books  # {id: book}
        self.genres, self.traits, self.pairs = {}, {}, {}
        alike = {}  # many books have the same genres: one vector for all of them, there is little memory on home servers
        for i, b in books.items():
            genres = tuple(sorted({g for link in b['links'] for g in link if g}))
            self.genres[i] = alike.setdefault(genres, dict.fromkeys(genres, 1.0))
        self._more(path)
        self.genre_index, self.trait_index, self.by_author = {}, {}, {}
        for vectors, index in ((self.genres, self.genre_index), (self.traits, self.trait_index)):
            for i, v in vectors.items():
                for f in v:
                    index.setdefault(f, []).append(i)
            numbers = {}
            for v in {id(v): v for v in vectors.values()}.values():  # what few books have tells more
                for f in v:
                    v[f] *= math.log(1 + len(books) / len(index[f]))
                size = math.sqrt(sum(x * x for x in v.values())) or 1
                for f in v:
                    x = round(v[f] / size, 3)
                    v[f] = numbers.setdefault(x, x)
        for i, b in books.items():
            for a in b['authors']:
                self.by_author.setdefault(a, []).append(i)
        self.places = {}  # {book: [(series, number)]}
        for s, x in whole.series.items():
            for b, n in x['books']:
                if b in books:
                    self.places.setdefault(b, []).append((s, n))
        self.inside = {}
        for b, rows in self.places.items():
            for s, n in rows:
                self.inside.setdefault(s, []).append((b, n))

    def _more(self, path):
        """Traits of books and pairs named by readers. Catalogs may have them or not."""
        try:
            db = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
        except sqlite3.Error:
            return
        try:
            tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
            if {'traits', 'book_traits'} <= tables:
                kind = dict(db.execute('select id,kind from traits'))
                for b, t, share in db.execute('select book_id,trait_id,share from book_traits'):
                    if b in self.books and kind.get(t) in KINDS:
                        self.traits.setdefault(b, {})[t] = KINDS[kind[t]] * (1.0 if share is None else float(share))
            if 'book_similars' in tables:
                worths = [.4 / (1 + n / 20) for n in range(100)]
                for b, other, place in db.execute('select book_id,similar_book_id,sort_order from book_similars'):
                    if b in self.books and other in self.books and b != other:
                        worth = worths[min(99, max(0, int(place or 0)))]
                        for x, y in ((b, other), (other, b)):
                            near = self.pairs.setdefault(x, {})
                            near[y] = max(near.get(y, 0), worth)
        except (sqlite3.Error, ValueError, TypeError):
            pass  # not what was expected: without them then
        finally:
            db.close()

    @staticmethod
    def _dot(a, b):
        return sum(x * b[f] for f, x in a.items() if f in b) if a and b else 0

    def like(self, a, b):
        """How much two books are alike, from 0 to about 1.5. About half of a catalog may have no traits: nothing is known against such
        a book, but a genre alone says little, and everything of one genre must not stand before what is really alike."""
        g = self._dot(self.genres[a], self.genres[b])
        ta, tb = self.traits.get(a), self.traits.get(b)
        near = .5 * g + (.5 * self._dot(ta, tb) if ta and tb else 0)
        same = .25 if set(self.books[a]['authors']) & set(self.books[b]['authors']) else 0
        return near + same + self.pairs.get(a, {}).get(b, 0)

    def sure(self, a, b):
        """Is it known what both are about, or have readers named them together? Otherwise only genre and author are compared."""
        return a in self.traits and b in self.traits or b in self.pairs.get(a, ())

    def enough(self, a, b, x):
        return x >= (ENOUGH if self.sure(a, b) else ENOUGH_GENRE)

    def around(self, a, most=400):
        """Books worth comparing with this one: with the same rare marks, by the same author, named by readers."""
        out = {}
        for v, index in ((self.genres[a], self.genre_index), (self.traits.get(a) or {}, self.trait_index)):
            rare = [f for f in v if len(index[f]) <= max(3000, len(self.books) // 10)] or sorted(v, key=lambda f: len(index[f]))[:1]
            vectors = self.genres if index is self.genre_index else self.traits
            for f in rare:
                x = v[f]
                for b in index[f]:
                    out[b] = out.get(b, 0) + x * vectors[b][f]
        for x in self.books[a]['authors']:
            for b in self.by_author[x]:
                out[b] = out.get(b, 0) + .25
        for b, x in self.pairs.get(a, {}).items():
            out[b] = out.get(b, 0) + x
        out.pop(a, None)
        rows = sorted(out, key=lambda b: (-out[b], b))
        # in their own measure: the traits of the others would leave no place to books without them
        return rows[:most] + [b for b in rows[most:] if not self.sure(a, b)][:most // 2] if a in self.traits else rows[:most]

    def worth(self, b):
        """What the community thinks of it: from .5 to 1; a few votes do not decide"""
        r = self.books[b]['ratings'].values()
        votes = sum(max(v, 1) for _, v in r)
        value = (sum(x * max(v, 1) for x, v in r) + 7 * 50) / (votes + 50)
        return .5 + .5 * min(1, max(0, (value - 6) / 3))

    def similar(self, a, limit=40, by_one=3):
        """[(book, how much)], the best first, not more than three by one author"""
        found = []
        for b in self.around(a):
            x = self.like(a, b)
            if self.enough(a, b, x) and self.books[b]['title'] != self.books[a]['title']:
                found.append((x * self.worth(b), b, x))
        return [(b, x) for _, b, x in self.mixed(sorted(found, key=lambda r: (-r[0], r[1])), by_one)][:limit]

    def mixed(self, rows, by_one):
        """Not a row of books by one author"""
        seen, out = {}, []
        for r in rows:
            who = tuple(sorted(self.books[r[1]]['authors'])) or r[1]
            seen[who] = seen.get(who, 0) + 1
            if seen[who] <= by_one:
                out.append(r)
        return out

    def too_early(self, b, heard):
        """Is there a book before it in its series that was not heard yet?"""
        return any(m is not None and n is not None and m < n and other not in heard for s, n in self.places.get(b, ()) for other, m in self.inside[s] if other != b)

    def series_of(self, b):
        """Series that are read in order. Where the books have no numbers, each stands for itself."""
        return {s for s, n in self.places.get(b, ()) if n is not None}


class Recs:
    """Part of Module."""
    likeness_kept = (None, None)
    likeness_lock = threading.Lock()
    likeness_used = 0
    picked = {}

    def recs_on(self):
        return bool(self.st.get('extras').get('recs', True))

    def likeness(self):
        whole = self.whole
        count = self.st.q('select count(*) n,coalesce(sum(id),0) s from cards where abs_id is not null')[0]
        key = id(whole), count['n'], count['s']
        with self.likeness_lock:  # a few people open the page at once: it is made by one of them
            if self.likeness_kept[0] != key:
                books = {}
                for r in self.st.q('select id from cards where abs_id is not null'):
                    if e := whole.editions.get(r['id']):
                        books[e['book']['id']] = e['book']
                self.likeness_kept = key, Likeness(whole, books, self.file('catalog.sqlite'))
                self.picked = {}
            self.likeness_used = time.time()
            return self.likeness_kept[1]

    def rest_recs(self):
        """Nobody opens the pages for a while: the memory goes back."""
        with self.likeness_lock:
            if self.likeness_kept[0] and self.likeness_used < time.time() - 900:
                self.likeness_kept, self.picked = (None, None), {}

    def note_news(self, before, fresh):
        """The catalog has brought these recordings. before: books that were in the library already."""
        now = int(time.time())
        for i in fresh:
            if e := self.cat.editions.get(i):
                self.st.q('insert or ignore into news values (?,?,?)', i, int(e['book']['id'] in before), now)
        self.st.q('delete from news where at<?', now - NEWS_DAYS * DAY)

    # ---------- taste ----------
    def taste(self, me):
        """({book: how much it was liked}, {books that were not liked}, {books heard or begun})"""
        whole, now = self.whole, time.time()
        rated, liked, bad, heard = {}, {}, set(), set()
        if self.st.get('extras')['own'] and self.st.get('extras')['ratings']:
            rated = {r['id']: (r['value'], r['at']) for r in self.st.q("select id,value,at from ratings where user=? and kind='book'", me['id'])}
        marks = {}
        ids = {r['abs_id']: r['id'] for r in self.st.q('select id,abs_id from cards where abs_id is not null')}
        for abs_id, (done, part, last) in (me.get('marks') or {}).items():
            if e := whole.editions.get(ids.get(abs_id)):
                b = e['book']['id']
                heard.add(b)
                old = marks.get(b, (False, 0, 0))
                marks[b] = done or old[0], max(part, old[1]), max(last, old[2])
        for b in set(marks) | set(rated):
            done, part, last = marks.get(b, (False, 0, 0))
            if b in rated:
                value, at = rated[b]
                heard.add(b)
                last = max(last / 1000, at or 0)
                much = {10: 1.3, 9: 1.2, 8: 1, 7: .7, 6: .4}.get(value, 0)
                if value <= 4:
                    bad.add(b)
            else:
                last /= 1000
                left = part < .5 and last < now - 60 * DAY  # begun and left
                much = .7 if done else 0 if left else .5
            if much:
                liked[b] = much * (.6 + .4 * .5 ** (max(0, now - last) / (180 * DAY)))
        return liked, bad, heard

    def picks(self, me, closed):
        """[(book, the liked book it is like)] for the shelf; they change a little from day to day"""
        like = self.likeness()
        liked, bad, heard = self.taste(me)
        day = int(time.time() // DAY)
        key = me['id'], day, tuple(sorted((b, round(x, 1)) for b, x in liked.items())), hash(frozenset(closed)), hash(frozenset(heard)), hash(frozenset(bad))
        if (kept := self.picked.get(me['id'])) and kept[0] == key:
            return kept[1]
        started = {s for b in heard for s in like.series_of(b)}  # their next books stand on the shelf "Continue series"
        found = {}
        for a in sorted((b for b in liked if b in like.books), key=lambda b: (-liked[b], b))[:30]:
            for b in like.around(a, 250):
                if b in heard or b in closed:
                    continue
                x = like.like(a, b)
                if like.enough(a, b, x):
                    found.setdefault(b, []).append((x * liked[a], a))
        rows = []
        for b, why in found.items():
            if like.series_of(b) & started or like.too_early(b, heard):
                continue
            why.sort(key=lambda r: (-r[0], r[1]))
            score = (why[0][0] + .15 * min(2, sum(x for x, _ in why[1:]))) * like.worth(b)
            if bad:
                score *= 1 - .5 * min(1, max((like.like(a, b) for a in bad if a in like.books), default=0))
            dice = int.from_bytes(hashlib.blake2b(f'{me["id"]}/{day}/{b}'.encode(), digest_size=4).digest(), 'big') / 2 ** 32
            rows.append((score * (1 + .15 * dice), b, why[0][1]))
        rows = like.mixed(sorted(rows, key=lambda r: (-r[0], r[1])), 2)
        out = [(b, a) for _, b, a in self.in_turn(rows, lambda r: like.sure(r[2], r[1]))][:60]
        if len(self.picked) > 200:
            self.picked.clear()
        self.picked[me['id']] = key, out
        return out

    @staticmethod
    def in_turn(rows, sure):
        """Every third place for books of which little is known yet, if they do not get it by themselves: otherwise
        half of the catalog would never come to the shelf."""
        known, other, out = [r for r in rows if sure(r)], [r for r in rows if not sure(r)], []
        while known or other:
            late = other and not any(not sure(r) for r in out[-2:]) and len(out) > 1
            out.append((other if not known or late or other and other[0][0] > known[0][0] else known).pop(0))
        return out

    def fresh(self, me, open_):
        """[(recording or None, book, why)]: what the last updates of the catalog have brought for this person, the newest first"""
        rows = self.st.q('select id,voice,at from news where at>? order by at desc,id desc', int(time.time()) - NEWS_DAYS * DAY)
        rows = [r for r in rows if r['id'] in open_ and r['id'] in self.whole.editions]
        if not rows:
            return []
        like, (liked, bad, heard) = self.likeness(), self.taste(me)
        E, series = self.whole.editions, {s for b in heard for s in like.series_of(b)}
        authors = {a for b, x in liked.items() if x >= .3 and b in like.books for a in like.books[b]['authors']}
        voices = {n for r in self.st.q("select id from ratings where user=? and kind='voice' and value>=8", me['id']) if r['id'] in E for n in E[r['id']]['reader_ids']}
        order, out, seen = ('series', 'voice', 'author', 'narrator', 'like'), [], set()
        top = sorted((b for b in liked if b in like.books), key=lambda b: (-liked[b], b))[:30]
        for r in rows:
            e = E[r['id']]
            b, name, near = e['book']['id'], None, None
            if b in seen or b in bad or b not in like.books:
                continue
            if r['voice'] and b in liked:
                why = 'voice'
            elif b in heard:
                continue
            elif like.series_of(b) & series:
                why = 'series'
            elif set(e['book']['authors']) & authors:
                why = 'author'
            elif set(e['reader_ids']) & voices:
                why = 'narrator'
            elif not r['voice'] and (near := max(((like.like(a, b), a) for a in top), default=None)) and near[0] >= (NEWS if like.sure(near[1], b) else NEWS_GENRE):
                why, name = 'like', like.books[near[1]]['title']
            else:
                continue
            seen.add(b)
            out.append((r['at'], order.index(why), r['id'] if r['voice'] else None, b, dict(fresh=why, **({'name': name} if name else {}))))
        out.sort(key=lambda r: (-(r[0] // DAY), r[1]))
        return [r[2:] for r in out]

    # ---------- lists for the pages ----------
    def open_to(self, me, token):
        """{recording: its card in Audiobookshelf} of all that this person may see"""
        hidden, seen = self.hidden_for(me), self.visible(me, token)
        return {r['id']: r['abs_id'] for r in self.st.q('select id,abs_id from cards where abs_id is not null')
                if r['id'] in self.whole.editions and r['id'] not in hidden and (seen is None or r['abs_id'] in seen)}

    def as_cards(self, me, rows, open_, limit):
        """[(recording or None, book, note)] -> cards, in the form the lists of Audiobookshelf have"""
        place, E, by_book = self.chooser(me), self.whole.editions, {}
        wanted = {b for i, b, _ in rows if i is None}
        for i in open_:
            if (b := E[i]['book']['id']) in wanted and (b not in by_book or place(i) < place(by_book[b])):
                by_book[b] = i
        picked = [(open_[i if i is not None else by_book[b]], note) for i, b, note in rows if i is not None or b in by_book][:limit + 5]
        if not picked:
            return []
        got = {x['id']: x for x in self.api('POST', '/api/items/batch/get', {'libraryItemIds': [a for a, _ in picked]})['libraryItems']}
        adult, out = (me.get('permissions') or {}).get('accessExplicitContent', True), []
        for abs_id, note in picked:
            if not (x := got.get(abs_id)) or not adult and x['media']['metadata'].get('explicit'):
                continue
            about = {k: v for k, v in x['media']['metadata'].items() if k not in ('authors', 'narrators', 'series', 'descriptionPlain')}
            media = {k: v for k, v in x['media'].items() if k not in HEAVY}
            out.append({**{k: v for k, v in x.items() if k not in ('libraryFiles', 'lastScan', 'scanVersion')}, 'media': {**media, 'metadata': about}, 'freeLibrary': note})
        return out[:limit]

    def my_shelves(self, me, token, limit):
        """The shelves "New for you" and "You may like". Empty ones do not come."""
        open_ = self.open_to(me, token)
        books = {self.whole.editions[i]['book']['id'] for i in open_}
        tr, out, titles = self.tr(), [], self.likeness().books
        fresh = self.fresh(me, open_)[:limit]
        new = {b for _, b, _ in fresh}
        picks = [(None, b, dict(like=titles[a]['title'])) for b, a in self.picks(me, set(titles) - books) if b not in new]
        for name, key, rows in (('new', 'FreeLibraryShelfNew', fresh), ('for-you', 'FreeLibraryShelfForYou', picks)):
            if cards := self.as_cards(me, rows, open_, limit):
                out.append(dict(id=f'free-library-{name}', label=tr[f'shelf_{name}'.replace('-', '_')], labelStringKey=key, type='book', entities=cards, total=len(cards)))
        return out

    def with_my_shelves(self, me, token, shelves, limit):
        """They stand after what was begun; the shelf "Discover", which is filled at random, gives its place to the picked one."""
        try:
            mine = self.my_shelves(me, token, limit)
        except (OSError, urllib.error.HTTPError) as x:
            log.warning('shelves of one\'s own: %s', x)
            return shelves
        if any(s['id'] == 'free-library-for-you' and len(s['entities']) >= 4 for s in mine):
            shelves = [s for s in shelves if s['id'] != 'discover']
        at = max((n + 1 for n, s in enumerate(shelves) if s['id'].startswith('continue-')), default=0)
        return shelves[:at] + mine + shelves[at:]

    def similar(self, me, x, token):
        """Books like this one, for its page. Nobody has to have heard anything."""
        if not self.recs_on():
            return []
        _, e = self.item(me, x['item'])
        b, like = e['book']['id'], self.likeness()
        if b not in like.books:
            return []
        rows = [(None, other, {}) for other, _ in like.similar(b)]
        cards = self.as_cards(me, rows, self.open_to(me, token), 12)
        return cards if len(cards) >= 2 else []
