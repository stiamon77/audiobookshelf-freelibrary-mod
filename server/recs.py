"""What to take next: books similar to a book, a shelf picked for the listener, and new books that concern him.

Everything is counted on this server, from the catalog and from what the listener has heard and rated.
Nothing is asked from outside, and nobody else sees it.

How alike two books are is a sum of points, a point for every doubling: what pairs named by readers have in common twice as often
as any two books gives one. Books of one author are met among such pairs 32 times more often, so the same author gives 5 points.
What is not known of a book gives nothing and takes nothing away: with only genres and annotations filled in the choice is rougher, but it is there.
"""
import hashlib
import heapq
import logging
import math
import re
import sqlite3
import threading
import time
import urllib.error
from array import array
from collections import Counter

log = logging.getLogger('freelib')
NEWS_TABLE = 'create table if not exists news (id integer primary key, voice integer not null, at integer not null);'
DAY = 86400
NEWS_DAYS = 60
READERS, AUTHOR, TRANSLATOR = 7, 5, 1
# the rarer a common mark is, the more it tells: points for every halving of the number of books that have it
GENRE, WORD = .2, .35
KINDS = {'plot': .62, 'place': .6, 'mood': .57, 'time': .65, 'age': .45}
MORE_GENRES, OTHER_GENRE = 2.2, -1.6  # for the second and the third common genre; nothing in common at all
YEARS = (5, 1.2), (15, .7), (30, .1), (60, -.3), (9999, -1.5)
ENOUGH, NEWS = 3, 5.5  # books less alike than this stand after the similar ones; a new book is told about from the second
MOST, AT_LEAST = 4, 5  # of ten books on the shelf not more than four for one reason; by genre alone at least every fifth
TASTE = 3  # with fewer liked books than this the best of all books help out
WORDS = 24
HEAVY = ('audioFiles', 'chapters', 'ebookFile', 'tracks', 'libraryItemId', 'missingParts')
A_WORD = re.compile('[а-яёa-z]{4,}')
ENDING = re.compile('(?:ся|[аеиоуыэюяйьё]|[аяие]м|[аяыи]х|[оеё][вм]|[аяиы]ми|[ое]го|[ое]му|ть|л)+$')


class Likeness:
    """How much the books of the library are alike. Made once for a state of the library, then only read."""

    def __init__(self, whole, books, path):
        self.books = books  # {id: book}
        self.genres, self.roots, self.traits, self.pairs, self.by_author, self.points = {}, {}, {}, {}, {}, {}
        alike = {}  # many books have the same genres: one record for all of them, there is little memory on home servers
        for i, b in books.items():
            for out, marks in (self.genres, {s or g for g, s in b['links']}), (self.roots, {g for g, _ in b['links']}):
                marks = tuple(sorted(marks - {None}))
                out[i] = alike.setdefault(marks, marks)
            for a in b['authors']:
                self.by_author.setdefault(a, []).append(i)
        kinds = self._more(path)
        self.genre_index, self.trait_index = self._index(self.genres, lambda g: GENRE), self._index(self.traits, kinds.get)
        self._words()
        self.translators = {}
        for e in getattr(whole, 'editions', {}).values():
            if e['translators'] and e['book']['id'] in books:
                self.translators.setdefault(e['book']['id'], set()).update(e['translators'])
        votes = [self._votes(b) for b in books.values()]
        known = [r for r, n in votes if n]
        self.middle = sum(known) / len(known) if known else 7.5
        self.good = {i: self._good(r, n) for i, (r, n) in zip(books, votes)}
        self.places = {}  # {book: [(series, number)]}
        for s, x in whole.series.items():
            for b, n in x['books']:
                if b in books:
                    self.places.setdefault(b, []).append((s, n))
        self.inside = {}
        for b, rows in self.places.items():
            for s, n in rows:
                self.inside.setdefault(s, []).append((b, n))

    def _rare(self, n):
        """How many times the library is halved until this many books are left. In a small library one cannot tell: it is taken as average."""
        return math.log2((len(self.books) + 400) / (n + 20))

    def _index(self, marks, points):
        out = {}
        for i, v in marks.items():
            for f in v:
                out.setdefault(f, array('I')).append(i)
        for f, v in out.items():
            self.points[f'{"t" if marks is self.traits else "g"}{f}'] = points(f) * self._rare(len(v))
        return out

    def _more(self, path):
        """Traits of books and pairs named by readers. Catalogs may have them or not."""
        kinds = {}
        try:
            db = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
        except sqlite3.Error:
            return kinds
        try:
            tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
            if {'traits', 'book_traits'} <= tables:
                kinds = {t: KINDS[k] for t, k in db.execute('select id,kind from traits') if k in KINDS}
                shares = {}
                for b, t, share in db.execute('select book_id,trait_id,share from book_traits'):
                    if b in self.books and t in kinds:
                        share = 1.0 if share is None else min(1.0, max(0.0, round(float(share), 2)))
                        self.traits.setdefault(b, {})[t] = shares.setdefault(share, share)
            if 'book_similars' in tables:
                worths = [READERS / (1 + n / 20) for n in range(100)]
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
        return kinds

    def _words(self):
        """The words an annotation stands out by. Endings are cut off: a planet and planets are the same."""
        number, of, counts = {}, {}, array('I')
        for i, b in self.books.items():
            if b.get('description'):
                mine = Counter()
                for w in A_WORD.findall(b['description'][:700].lower()):
                    if (n := number.get(w)) is None:
                        short = ENDING.sub('', w)[:7]
                        short = '=' + (short if len(short) > 3 else w[:4])
                        if (n := number.get(short)) is None:
                            n = number[short] = len(counts)
                            counts.append(0)
                        number[w] = n
                    mine[n] += 1
                for n in mine:
                    counts[n] += 1
                of[i] = array('I', (n for n, x in mine.items() for _ in range(min(x, 2))))
        most = max(8, len(self.books) * .06)
        self.word_points = array('f', (WORD * self._rare(n) if 1 < n <= most else 0 for n in counts))
        self.words, self.word_index = {}, {}
        for i, v in of.items():
            mine = Counter(n for n in v if self.word_points[n])
            best = heapq.nlargest(WORDS, mine, key=lambda n: (mine[n] * self.word_points[n], n))
            if best:
                self.words[i] = array('I', best)
                for n in best:
                    self.word_index.setdefault(n, array('I')).append(i)

    @staticmethod
    def _votes(b):
        """(rating, votes) of all sites together"""
        r = b['ratings'].values()
        votes = sum(max(v, 1) for _, v in r)
        return (sum(x * max(v, 1) for x, v in r) / votes, votes) if votes else (0, 0)

    def _good(self, rating, votes):
        """What the community thinks of it, in the same points: a few votes do not decide, no votes say nothing"""
        if not votes:
            return 0
        return round((rating - self.middle) * votes / (votes + 50) + max(0, min(.7, math.log10(votes) / 2 - .75)), 2)

    @staticmethod
    def _sum(points):
        """Common marks repeat one another, so each next one adds less"""
        return sum(x * .7 ** n for n, x in enumerate(sorted(points, reverse=True)))

    def like(self, a, b):
        """(points, the main reason): how much two books are alike"""
        A, B, p = self.books[a], self.books[b], self.points
        same = set(self.genres[a]) & set(self.genres[b])
        genre = sum(p[f'g{g}'] for g in same) + MORE_GENRES * min(2, len(same) - 1) if same else 0
        other = not same and self.roots[a] and self.roots[b] and not set(self.roots[a]) & set(self.roots[b])
        ta, tb = self.traits.get(a) or {}, self.traits.get(b) or {}
        traits = self._sum([p[f't{t}'] * math.sqrt(x * tb[t]) for t, x in ta.items() if t in tb])
        words = min(5, self._sum([self.word_points[w] for w in set(self.words.get(a, ())) & set(self.words.get(b, ()))]))
        about = sorted((genre, traits, words), reverse=True)  # three ways to say the same
        x = about[0] + .5 * (about[1] + about[2]) + (OTHER_GENRE if other else 0)
        near, author = self.pairs.get(a, {}).get(b, 0), bool(set(A['authors']) & set(B['authors']))
        x += near + AUTHOR * author
        if not author and self.translators.get(a, set()) & self.translators.get(b, set()):
            x += TRANSLATOR
        if A.get('year') and B.get('year'):
            x += next(v for most, v in YEARS if abs(A['year'] - B['year']) <= most)
        return x, 'readers' if near else 'author' if author else 'traits' if traits >= max(genre, words) else 'words' if words > genre else 'genre'

    def around(self, a, most=150):
        """Books worth comparing with this one. Each reason brings its own, the best by this reason: the well described must not push out the rest."""
        out, p, good = set(self.pairs.get(a, ())), self.points, self.good
        for x in self.books[a]['authors']:
            out.update(self.by_author[x])
        limit = max(3000, len(self.books) // 10)
        for mine, index, key in ((self.genres[a], self.genre_index, 'g'), (self.traits.get(a) or (), self.trait_index, 't'), (self.words.get(a, ()), self.word_index, 'w')):
            rare = [f for f in mine if len(index[f]) <= limit] or sorted(mine, key=lambda f: len(index[f]))[:1]
            found = {}
            for f in rare:
                x = self.word_points[f] if key == 'w' else p[f'{key}{f}'] + (MORE_GENRES if key == 'g' else 0)
                for b in index[f]:
                    found[b] = found.get(b, 0) + x
            out.update(heapq.nlargest(most, found, key=lambda b: (found[b] + good[b], b)))
        out.discard(a)
        return out

    def similar(self, a, limit=40, by_one=3):
        """[(book, points)], the best first, not more than three by one author"""
        found = []
        for b in self.around(a):
            x, _ = self.like(a, b)
            if self.fits(a, b, x) and self.books[b]['title'] != self.books[a]['title']:
                found.append((x + self.good[b], b, x))
        found.sort(key=lambda r: (r[2] < ENOUGH, -r[0], r[1]))  # what has only the genre in common fills the places that are left
        found, of = self.mixed(found, by_one), Counter()
        for n, (score, b, x) in enumerate(found):  # the second and the third book of one author a little lower
            who = tuple(sorted(self.books[b]['authors']))
            found[n] = score - 2 * of[who], b, x
            of[who] += 1
        return [(b, x) for _, b, x in sorted(found, key=lambda r: (r[2] < ENOUGH, -r[0], r[1]))][:limit]

    def fits(self, a, b, x):
        """Alike, or at least of the same genre: where nothing more is known of the books this is all there is"""
        return x >= ENOUGH or x > .3 and not set(self.genres[a]).isdisjoint(self.genres[b])

    def mixed(self, rows, by_one):
        """Not a row of books by one author"""
        seen, out = {}, []
        for r in rows:
            who = tuple(sorted(self.books[r[1]]['authors'])) or r[1]
            seen[who] = seen.get(who, 0) + 1
            if seen[who] <= by_one:
                out.append(r)
        return out

    def best(self, liked, dice, skip):
        """[(points, book)]: the best of all books, for those of whom little is known. Those in the genres of the liked books go first."""
        near = {g for a in liked for g in self.genres[a]}
        rows = []
        for b, x in self.books.items():
            if x['ratings'] and not skip(b):
                rating, votes = self._votes(x)
                value = (rating * votes + self.middle * 300) / (votes + 300)
                if votes >= 20 and value > self.middle:
                    rows.append((value + .5 * bool(near & set(self.genres[b])) + .6 * dice(b), b))
        seen, out = {}, []
        for r in self.mixed(sorted(rows, key=lambda r: (-r[0], r[1])), 1):  # of every kind, not one genre that is rated high
            root = self.roots[r[1]][:1]
            seen[root] = seen.get(root, 0) + 1
            out.append((r[0] - .15 * seen[root], r[1]))
        return [(3 * (x - self.middle), b) for x, b in sorted(out, key=lambda r: (-r[0], r[1]))[:60]]  # what is like a liked book is worth more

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
        """[(book, the liked book it is like, why)] for the shelf; they change a little from day to day.
        why: readers, author, traits, words, genre, and top without a liked book"""
        like = self.likeness()
        liked, bad, heard = self.taste(me)
        day = int(time.time() // DAY)
        key = me['id'], day, tuple(sorted((b, round(x, 1)) for b, x in liked.items())), hash(frozenset(closed)), hash(frozenset(heard)), hash(frozenset(bad))
        if (kept := self.picked.get(me['id'])) and kept[0] == key:
            return kept[1]
        started = {s for b in heard for s in like.series_of(b)}  # their next books stand on the shelf "Continue series"

        def dice(b):
            return int.from_bytes(hashlib.blake2b(f'{me["id"]}/{day}/{b}'.encode(), digest_size=4).digest(), 'big') / 2 ** 32

        def skip(b):
            return b in heard or b in closed or b in bad or like.series_of(b) & started or like.too_early(b, heard)
        known, found = sorted((b for b in liked if b in like.books), key=lambda b: (-liked[b], b))[:30], {}
        for a in known:
            for b in like.around(a, 100):
                x, why = like.like(a, b)
                if like.fits(a, b, x):
                    found.setdefault(b, []).append((x * liked[a], a, why))
        rows = []
        for b, near in found.items():
            if skip(b):
                continue
            near.sort(key=lambda r: (-r[0], r[1]))
            score = near[0][0] + .15 * min(12, sum(r[0] for r in near[1:])) + like.good[b]
            if bad:
                score -= .5 * max((like.like(a, b)[0] for a in bad if a in like.books), default=0)
            rows.append((score + 1.5 * dice(b), b, near[0][1], near[0][2]))
        rows, of = like.mixed(sorted(rows, key=lambda r: (-r[0], r[1])), 2), Counter()
        for n, r in enumerate(rows):  # not all of them after one liked book
            rows[n] = (r[0] - .5 * of[r[2]], *r[1:])
            of[r[2]] += 1
        rows = self.in_turn(sorted(rows, key=lambda r: (-r[0], r[1])))[:60]
        if len(known) < TASTE or len(rows) < 20:
            there = {r[1] for r in rows}
            top = [(x, b, None, 'top') for x, b in like.best(known, dice, lambda b: b in there or skip(b))]
            rows = (self.in_turn(rows + top) if len(known) < TASTE else rows + top)[:60]
        out = [r[1:] for r in rows]
        if len(self.picked) > 200:
            self.picked.clear()
        self.picked[me['id']] = key, out
        return out

    @staticmethod
    def in_turn(rows):
        """Steps of a ladder: the best go first, but no reason takes more than its part while there are others. So the shelf does not
        become ten books by the liked authors, and books of which only the genre is known do not stay out of sight."""
        steps, out = {}, []
        for r in rows:
            steps.setdefault('genre' if r[3] in ('genre', 'words') else r[3], []).append(r)
        while steps:
            last = Counter('genre' if r[3] in ('genre', 'words') else r[3] for r in out[-9:])
            free = [s for s in steps if last[s] < MOST] or list(steps)
            if 'genre' in free and len(out) >= AT_LEAST - 1 and not any(r[3] in ('genre', 'words') for r in out[1 - AT_LEAST:]):
                free = ['genre']
            step = max(free, key=lambda s: steps[s][0][0])
            out.append(steps[step].pop(0))
            if not steps[step]:
                del steps[step]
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
            elif not r['voice'] and (near := max(((like.like(a, b)[0], a) for a in top), default=None)) and near[0] >= NEWS:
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
        hidden, seen = self.hidden_for(me) | self.too_young(me), self.visible(me, token)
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
        wanted = {self.whole.editions[i]['book']['id'] for i in self.wished(me) if i in self.whole.editions}  # already on the list "Want to listen"
        picks = [(None, b, dict(like=titles[a]['title'], why=why) if a else dict(why=why)) for b, a, why in self.picks(me, set(titles) - books | wanted) if b not in new]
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
        if any(s['id'] == 'free-library-for-you' and sum('like' in x['freeLibrary'] for x in s['entities']) >= 4 for s in mine):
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
