"""What belongs to each listener: ratings and stop lists.

A stop list works through Audiobookshelf's own permissions, so it holds in every app: books get a tag that
belongs to one person, and that person is not allowed to see books with this tag. Administrators may also
keep a common list, which hides books from everybody who is not an administrator.
"""
import base64
import json
import logging
import re
import secrets
import time
import urllib.error
import urllib.parse
import zlib

from catalog import num
from pick import read

log = logging.getLogger('freelib')
ALL = '*'  # owner of the common stop list
KINDS = ('genre', 'author', 'narrator', 'book')
WORKER = 'free-library'
PAGES = re.compile(r'/api/(?:libraries/([\w-]+)/(items|series|authors|personalized|search)|authors/[\w-]+)')
TABLES = '''
    create table if not exists ratings (user text, kind text, id integer, value integer, at integer, primary key (user, kind, id));
    create table if not exists stops (owner text, kind text, id integer, name text, primary key (owner, kind, id));
    create table if not exists mains (owner text, book integer, item integer, primary key (owner, book));
'''


class Personal:
    """Part of Module: uses its state, catalog and api()."""

    # ---------- ratings ----------
    def average(self, kind, i):
        r = self.st.q('select avg(value) a,count(*) n from ratings where kind=? and id=?', kind, i)[0]
        return (r['a'], r['n']) if r['n'] else None

    def own(self, e, i):
        """Ratings given on this server: of the book and of this recording."""
        x = self.st.get('extras')
        return (self.average('book', e['book']['id']), self.average('voice', i)) if x['ratings'] and x['own'] else None

    def rate(self, me, x):
        extras = self.st.get('extras')
        if not (extras['ratings'] and extras['own']):
            raise self.Fail('forbidden')
        i, e = self.item(me, x['item'])
        kind, value = x['kind'], int(x['value'])
        if kind not in ('book', 'voice') or not 0 <= value <= 10:
            raise self.Fail('internal')
        target = e['book']['id'] if kind == 'book' else i
        if value:
            self.st.q('insert or replace into ratings values (?,?,?,?,?)', me['id'], kind, target, value, int(time.time()))
        else:
            self.st.q('delete from ratings where user=? and kind=? and id=?', me['id'], kind, target)
        self.texts_due.add(e['book']['id'])  # the average stands in the description, there every app shows it
        self.due.set()
        return self.about(me, x['item'], x.get('lang'))

    # ---------- one book ----------
    def item(self, me, abs_id):
        p = me.get('permissions') or {}
        if me.get('type') == 'guest' or not p.get('accessAllLibraries') and self.st.get('library_id') not in (me.get('librariesAccessible') or p.get('librariesAccessible') or []):
            raise self.Fail('forbidden')
        r = self.st.q('select id from cards where abs_id=?', abs_id)
        e = self.whole.editions.get(r[0]['id']) if r and self.whole else None
        if not e:
            raise self.Fail('not_found')
        return r[0]['id'], e

    def about(self, me, abs_id, lang=None):
        """The block on the page of a book."""
        try:
            i, e = self.item(me, abs_id)
        except self.Fail:
            return None  # another library, a podcast, a guest
        tr, x, b = self.tr(lang), self.st.get('extras'), e['book']
        row = next(iter(self.st.q('select state,error,asked,asked_by,again_at from items where id=?', i)), None) or dict(state='own', error=None, asked=None, asked_by=None, again_at=None)
        waiting, now = [x for x in self.waiting() if x not in self.loading], self.loading.get(i)
        state = row['state'] if row['state'] in ('audio', 'own', 'text') else 'loading' if now else 'queued' if i in waiting else 'stub'

        def mark(kind, target):
            mine = self.st.q('select value from ratings where user=? and kind=? and id=?', me['id'], kind, target)
            a = self.average(kind, target)
            return dict(mine=mine[0]['value'] if mine else 0, average=round(a[0], 1) if a else None, votes=a[1] if a else 0)
        hide = [dict(kind='book', id=b['id'], name=b['title'])] + [dict(kind='author', id=a, name=self.whole.people[a]) for a in b['authors'][:5]] \
            + [dict(kind='narrator', id=n, name=self.whole.readers[n]) for n in e['reader_ids'][:5]] \
            + [dict(kind='genre', id=g, name=name) for g, name in self.genres_of(b, tr)]
        return dict(
            state=state, place=waiting.index(i) + 1 if state == 'queued' else 0, paused=self.paused, again_at=row['again_at'] if state == 'stub' else None,
            current=self.now(now) if state == 'loading' else None, error=row['error'] if state == 'stub' and (row['error'] != 'low_space' or self.low_space) else None,
            size=round((self.st.q('select sum(size) s from files where item=?', i)[0]['s'] if state == 'audio' else 0) or self.whole.size(e)),
            text=self.text_info(me, i, e), wish=i in self.wished(me), wish_at=None if state == 'text' else self.wish_next(),
            can_cancel=state in ('loading', 'queued') and self.may_cancel(me, row['asked_by']), can_download=state not in ('own', 'text') and self.may_download(me), can_remove=state not in ('own', 'text') and self.may_remove(me),
            community=dict(rating=round(rated[0], 1), votes=rated[1]) if (rated := x['ratings'] and x['community'] and self.whole.rating(e)) else None,
            book=mark('book', b['id']) if x['ratings'] and x['own'] else None, voice=mark('voice', i) if x['ratings'] and x['own'] and state != 'text' else None,
            series=self.series_paths(b) if self.st.get('nested_series') else [],
            hide=hide if any(self.may_list(me)) else [])

    def authors(self, me):
        """{author: average of his books in the library, by the community and by this server}. A book counts once, whoever reads it."""
        x, own, out = self.st.get('extras'), {}, {}
        if not self.cat or me['type'] == 'guest' or not x['ratings']:
            return {}
        if x['own']:
            own = {r['id']: r['a'] for r in self.st.q("select id,avg(value) a from ratings where kind='book' group by id")}
        books = {}
        for r in self.st.q('select id from cards where gone=0'):
            if e := self.whole.editions.get(r['id']):
                books[e['book']['id']] = e
        for b, e in books.items():
            site = self.whole.rating(e) if x['community'] else None
            for a in e['book']['authors']:
                marks = out.setdefault(self.whole.people[a], ([], []))
                if site:
                    marks[0].append(site[0])
                if b in own:
                    marks[1].append(own[b])
        return {name: [round(sum(m) / len(m), 1) if m else None for m in marks] for name, marks in out.items()}

    def narrator_ratings(self):
        """What a recording's narrators get for all their recordings, from everybody on this server: function(recording) -> average, votes"""
        x, votes = self.st.get('extras'), {}
        if x['ratings'] and x['own']:
            for r in self.st.q("select id,value from ratings where kind='voice'"):
                votes.setdefault(r['id'], []).append(r['value'])
        readers = {i: set(self.whole.editions[i]['reader_ids']) for i in votes if i in self.whole.editions}

        def of(i):
            mine = set(self.whole.editions[i]['reader_ids'])
            all_ = [v for j, theirs in readers.items() if j == i or mine & theirs for v in votes[j]]
            return dict(average=round(sum(all_) / len(all_), 1), votes=len(all_)) if all_ else None
        return of if x['ratings'] and x['own'] else None

    def voices(self, me, abs_id):
        """All recordings of the same book that this listener may see; the asked one comes first."""
        try:
            i, e = self.item(me, abs_id)
        except self.Fail:
            return []
        rows = self.st.q('select id,abs_id,state from cards where abs_id is not null')
        state, ids = {r['id']: r['state'] for r in rows}, {r['id']: r['abs_id'] for r in rows}  # also those left on the disk after the choice was changed
        out = [x for x, y in self.whole.editions.items() if y['book']['id'] == e['book']['id'] and x in ids]
        hidden = self.hidden_for(me)
        out = [x for x in out if x not in hidden]
        p = me.get('permissions') or {}
        if len(out) > 1 and not p.get('accessAllTags'):  # restrictions set by an administrator
            chosen = set(me.get('itemTagsSelected') or p.get('itemTagsSelected') or [])
            tags = {x['id']: set(x['media'].get('tags') or []) for x in self.api('POST', '/api/items/batch/get', {'libraryItemIds': [ids[x] for x in out]})['libraryItems']}
            deny = p.get('selectedTagsNotAccessible')
            out = [x for x in out if bool(tags.get(ids[x], set()) & chosen) != bool(deny)]
        E = self.whole.editions
        out.sort(key=lambda x: (x != i, E[x]['code'] != e['code'], ', '.join(E[x]['readers'])))
        langs, rating, main = self.tr().get('langs', {}), self.narrator_ratings(), self.main_of(me)
        return [dict(item=ids[x], text=E[x].get('kind') == 'text', sound=self.sound_of(E[x], state[x]), main=main(x), rating=rating and rating(x), rated=bool(rating), narrators=E[x]['readers'], seconds=E[x]['seconds'], lang=langs.get(E[x]['code'], E[x]['lang']) if E[x]['code'] != e['code'] or x == i else None)
                for x in out]

    def genres_of(self, b, tr):
        """[(genre, its name)] of a book, the narrower ones first"""
        names = tr.get('genres', {})
        return [(g, names.get(self.whole.genre_names[g], self.whole.genre_names[g])) for g in dict.fromkeys(g for link in b['links'] for g in reversed(link) if g)]

    def known(self, me, abs_ids, limit=5000):
        """[(recording, abs item, state)] of the asked items that belong to the module"""
        p = me.get('permissions') or {}
        mine = p.get('accessAllLibraries') or self.st.get('library_id') in (me.get('librariesAccessible') or p.get('librariesAccessible') or [])
        if me['type'] == 'guest' or not mine or not self.cat:
            return []
        asked = [str(i) for i in abs_ids][:limit]
        rows = self.st.q(f"select id,abs_id,state from cards where abs_id in ({','.join('?' * len(asked))})", *asked)
        return [(r['id'], r['abs_id'], r['state']) for r in rows if r['id'] in self.whole.editions]

    def cards(self, me, x, token):
        """{abs item: ratings (community, the book and the recording on this server), is the audio here, its size, whom and what a stop list can take} for the cards on the screen"""
        out, tr = {}, self.tr()
        marks_of, main, hidden, voices = self.marks(), self.main_of(me), self.hidden_for(me), {}
        seen = self.visible(me, token)
        for r in self.st.q('select id,abs_id from cards where abs_id is not null'):
            if (e := self.whole and self.whole.editions.get(r['id'])) and r['id'] not in hidden and (seen is None or r['abs_id'] in seen):
                voices[e['book']['id']] = voices.get(e['book']['id'], 0) + (e.get('kind') != 'text')
        rows, wished = self.known(me, x['items']), self.wished(me)
        disk = {r['item']: r['s'] for r in self.st.q(f"select item,sum(size) s from files where item in ({','.join(str(i) for i, _, state in rows if state == 'audio') or 'null'}) group by item")}
        texts = {r['item'] for r in self.st.q("select item from texts where state='here'")}
        for i, abs_id, state in rows:
            e, marks = self.whole.editions[i], marks_of(i)
            out[abs_id] = dict(book=e['book']['id'], voices=voices.get(e['book']['id'], 1), main=main(i), rating=[round(x, 1) if x else None for x in marks], audio=None if state in ('own', 'text') else state == 'audio', sound=self.sound_of(e, state), text=('here' if i in texts else 'away') if e.get('text') and (i in texts or self.text_of(i)) else 'here' if e.get('own_text') else None, size=round(disk.get(i) or self.whole.size(e)),
                               narrators=[self.whole.readers[n] for n in e['reader_ids'][:5]], genres=self.genres_of(e['book'], tr), wish=i in wished)
        return out

    @staticmethod
    def sound_of(e, state):
        """'here', 'away' (to be downloaded) or None: nobody reads this one aloud"""
        if state == 'text' or state == 'own' and not e['seconds']:
            return None
        return 'away' if state == 'stub' else 'here'

    def marks(self):
        """recording -> its ratings: community, the book and the recording on this server; None where there is none"""
        x = self.st.get('extras')
        own = {(r['kind'], r['id']): r['a'] for r in self.st.q('select kind,id,avg(value) a from ratings group by kind,id')} if x['ratings'] and x['own'] else {}

        def of(i):
            e = self.whole.editions[i]
            site = self.whole.rating(e) if x['ratings'] and x['community'] else None
            return site and site[0], own.get(('book', e['book']['id'])), own.get(('voice', i))
        return of

    def sorts(self):
        """Ratings the shelf can be sorted by"""
        x = self.st.get('extras')
        return ['community'] * bool(x['ratings'] and x['community']) + ['book', 'voice'] * bool(x['ratings'] and x['own'])

    # ---------- one card for a book ----------
    def hidden_for(self, me):
        """Recordings that stop lists hide from this person."""
        if not self.st.get('extras')['stops']:
            return set()
        return self.hidden(me['id']) | (set() if me['type'] in ('root', 'admin') else self.hidden(ALL))

    def adult(self, i):
        """Is it for adults only?"""
        return bool(self.whole and i in self.whole.editions and self.whole.editions[i]['book'].get('adult'))

    def too_young(self, me):
        """Recordings for adults, when this person may not see them. Audiobookshelf leaves them out of its lists itself."""
        if (me.get('permissions') or {}).get('accessExplicitContent', True):
            return set()
        return {i for i in self.whole.editions if self.adult(i)}

    def visible(self, me, token):
        """Items this person may see, when an administrator has closed some by tags; None: all of them, but for the stop lists."""
        p = me.get('permissions') or {}
        tags = set(me.get('itemTagsSelected') or p.get('itemTagsSelected') or []) - {x['tag'] for x in self.st.get('stop_tags').values()}
        if p.get('accessAllTags') or p.get('selectedTagsNotAccessible') and not tags:
            return None
        return {r['id'] for r in self.kept(me, f"/api/libraries/{self.st.get('library_id')}/items?limit=0&minified=1", token)['results']}

    def chooser(self, me):
        """function(recording) -> sort key: of the recordings of a book the first one stands on the shelves.

        What this person did himself goes first: chose it, rated its voice, listened to it. Then what the administrator
        chose for everybody, the ratings, the language, what is on the server already, and at last the alphabet."""
        x, E = self.st.get('extras'), self.whole.editions
        rated = x['ratings'] and x['own']
        mains = {(r['owner'] == ALL, r['item']) for r in self.st.q('select owner,item from mains where owner in (?,?)', me['id'], ALL)}
        mine = {r['id']: r['value'] for r in self.st.q("select id,value from ratings where kind='voice' and user=?", me['id'])} if rated else {}
        votes = {r['id']: r['a'] for r in self.st.q("select id,avg(value) a from ratings where kind='voice' group by id")} if rated else {}
        general = self.narrator_ratings()
        heard, rows = me.get('heard') or {}, self.st.q('select id,abs_id,state from cards')
        at = {r['id']: heard.get(r['abs_id'], 0) for r in rows}
        here = {r['id'] for r in rows if r['state'] in ('audio', 'own')}
        lang = self.language()

        def of(i):
            own, vote = mine.get(i, 0), votes.get(i)
            if vote is None and general and (g := general(i)):
                vote = g['average']
            return ((False, i) not in mains, 0 < own < 5, -own, -at.get(i, 0), (True, i) not in mains,
                    -(5 if vote is None else vote),  # without ratings it is neither good nor bad
                    E[i].get('kind') == 'text',  # to listen comes first here
                    E[i]['code'].split('-')[0].lower() != lang, i not in here, ', '.join(E[i]['readers']).casefold(), i)
        return of

    def language(self):
        try:
            return (self.abs.status().get('language') or 'en').split('-')[0].lower()
        except OSError:
            return 'en'

    def main(self, me, x):
        """Make a recording the main one of its book, or take that back: for oneself (`mine`), for all listeners (`common`)."""
        i, e = self.item(me, x['item'])
        if x.get('common') is not None and me['type'] not in ('root', 'admin'):
            raise self.Fail('forbidden')
        for owner, on in ((me['id'], x.get('mine')), (ALL, x.get('common'))):
            if on:
                self.st.q('insert or replace into mains values (?,?,?)', owner, e['book']['id'], i)
            elif on is not None:
                self.st.q('delete from mains where owner=? and item=?', owner, i)
        return dict(main=self.main_of(me)(i))

    def main_of(self, me):
        """function(recording) -> is it the main one [for this person, for everybody]"""
        mains = {(r['owner'] == ALL, r['item']) for r in self.st.q('select owner,item from mains where owner in (?,?)', me['id'], ALL)}
        return lambda i: [(False, i) in mains, (True, i) in mains]

    def page(self, me, x, token):
        """A list of Audiobookshelf, asked for on behalf of the listener, with his filters and rights: a shelf, the home page, search, an author.
        Books with several recordings stand in it once, and it may be sorted by a rating, which Audiobookshelf itself cannot do.
        Whatever is not for the module it refuses, then the web client asks Audiobookshelf itself."""
        url = urllib.parse.urlsplit(x['path'])
        q = dict(urllib.parse.parse_qsl(url.query))
        m = PAGES.fullmatch(url.path)
        lib, one, nested = self.st.get('library_id'), self.st.get('one_card'), self.st.get('nested_series')
        by = q.get('sort', '').partition('freeLibrary.')[2]
        pick = read(q.pop('pick', None)) if m and m[2] == 'items' else None
        if pick:  # a folded series is not a book: with conditions every book stands for itself
            q.pop('collapseseries', None)
        if not m or not self.cat or not lib or m[1] and m[1] != lib or me['type'] == 'guest' or not (one or by or nested or pick or m[2] == 'personalized' and self.recs_on()):
            raise self.Fail('not_found')
        kind = m[2] or 'author'
        ids = {r['abs_id']: r['id'] for r in self.st.q('select id,abs_id from cards where abs_id is not null') if r['id'] in self.whole.editions}
        E, place = self.whole.editions, self.chooser(me) if one else None

        def ask(q):
            return self.abs.call('GET', url.path + ('?' + urllib.parse.urlencode(q) if q else ''), token, timeout=120)

        def once(rows, key=lambda r: r['id']):
            """The rows without the other recordings of the same books; what is left stands where the first of them stood."""
            if not one:
                return rows
            best = {}
            for r in rows:
                if (i := ids.get(key(r))) is not None:
                    b = E[i]['book']['id']
                    if b not in best or place(i) < place(ids[key(best[b])]):
                        best[b] = r
            out, seen = [], set()
            for r in rows:
                i = ids.get(key(r))
                b = i is not None and E[i]['book']['id']
                if i is None:
                    out.append(r)
                elif b not in seen:
                    seen.add(b)
                    out.append(best[b])
            return out

        def series(row):
            if one and row.get('books'):
                row = dict(row, books=once(row['books']))
                if 'numBooks' in row:
                    row['numBooks'] = len(row['books'])
            return row

        def folded(row):
            """A series folded into one card."""
            c = row.get('collapsedSeries')
            if one and c and c.get('libraryItemIds'):
                left = once(c['libraryItemIds'], key=str)
                row = dict(row, collapsedSeries=dict(c, libraryItemIds=left, numBooks=len(left)))
            return row

        def shelf(rows):
            """Folded series are not books: they stay, and the books between them are thinned out."""
            if one:
                left = {id(r) for r in once([r for r in rows if not r.get('collapsedSeries')])}
                rows = [folded(r) for r in rows if r.get('collapsedSeries') or id(r) in left]
            if nested and q.get('collapseseries') == '1' and not q.get('filter', '').startswith('series.'):
                rows = self.fold_up(me, rows, ids, once, q, url.path, token)
            return rows

        def outer(rows):
            """Of the series only those that are not part of another one, with the number of the series inside."""
            if not nested:
                return rows
            names = {r['name'] for r in rows}
            inner = self.inner(names)
            return [dict(r, subseries=len(self.names_below(r['name']) & names)) for r in rows if r['name'] not in inner]

        def authors(rows):
            if not one:
                return rows
            hidden, books, seen = self.hidden_for(me) | self.too_young(me), {}, self.visible(me, token)
            for abs_id, i in ids.items():
                if i not in hidden and (seen is None or abs_id in seen):
                    for a in E[i]['book']['authors']:
                        books.setdefault(self.whole.people[a], set()).add(E[i]['book']['id'])
            return [dict(a, numBooks=len(books[a['name']])) if a.get('name') in books and 'numBooks' in a else a for a in rows]

        if kind == 'author':
            got = ask(q)
            if got.get('libraryId') != lib:
                return got
            return dict(got, **({'libraryItems': once(got['libraryItems'])} if got.get('libraryItems') else {}),
                        **({'series': self.author_series([dict(s, items=once(s['items'])) if s.get('items') else s for s in got['series']], ids, nested)} if got.get('series') else {}))
        if kind == 'search':
            limit = int(q.get('limit') or 12)
            got = ask(dict(q, limit=limit * 4))
            for name, rows in got.items():
                if isinstance(rows, list):
                    rows = once(rows, lambda r: r['libraryItem']['id']) if name == 'book' else authors(rows) if name == 'authors' \
                        else [dict(r, books=once(r['books'])) if r.get('books') else r for r in rows] if name == 'series' else rows
                    got[name] = rows[:limit]
            return got
        if kind == 'personalized':
            limit = int(q.get('limit') or 10)
            got = ask(dict(q, limit=limit * 4))
            for s in got:
                rows = s['entities']
                if s['id'] == 'recent-series' and nested:  # there are five of them, mostly parts of one another
                    rows = outer(self.kept(me, f'/api/libraries/{lib}/series?limit=1000000&minified=1&sort=addedAt&desc=1', token)['results'])[:5]
                if s['id'] == 'continue-series' and (one or nested):
                    rows = self.next_books(me, rows, ids, one, nested, token)
                if s['type'] == 'book' and s['id'] not in ('continue-listening', 'continue-reading', 'listen-again', 'read-again'):
                    rows = once(rows)
                s['entities'] = ([series(r) for r in rows] if s['type'] == 'series' else authors(rows) if s['type'] == 'authors' else rows)[:limit]
            got = [s for s in got if s['entities']]  # the phone app draws an empty shelf too
            return self.with_my_shelves(me, token, got, limit) if self.recs_on() else got
        # the cards show other numbers than Audiobookshelf counts, so their order is made here too
        count = {'numBooks': lambda r: len(r['books']) if 'books' in r else r.get('numBooks') or 0,
                 'totalDuration': lambda r: sum(b['media'].get('duration') or 0 for b in r.get('books') or [])}.get(q.get('sort')) if one and kind != 'items' else None
        if not by and not count and kind != 'items' and not (kind == 'series' and nested):
            got = ask(q)
            for name in ('results', 'authors'):
                if isinstance(got.get(name), list):
                    got[name] = [series(r) for r in got[name]] if kind == 'series' else authors(got[name])
            return got
        if not by and q.get('filter') == 'issues':  # here every recording matters
            raise self.Fail('not_found')
        # Audiobookshelf gives pages of recordings, so the whole shelf is asked for and the pages are made here
        if kind == 'items' and not (one or by or pick or x.get('whole') or nested and q.get('collapseseries') == '1'):
            raise self.Fail('not_found')
        limit, number, down = max(0, int(q.pop('limit', 0))), max(0, int(q.pop('page', 0))), q.get('desc', '1' if by else '0') == '1'
        if by:
            if by not in ('community', 'book', 'voice'):
                raise self.Fail('internal')
            q.pop('desc', None)
            q['sort'] = 'media.metadata.title' if kind == 'items' else 'name'
        if kind == 'series':
            q['limit'] = 1000000  # for series no limit means none of them
        got = self.kept(me, url.path + '?' + urllib.parse.urlencode(sorted(q.items())), token)
        rows = got.get('results') or got.get('authors') or []
        if kind == 'items' and (hidden := self.hidden_for(me)):  # just hidden, and the kept shelf does not know it yet
            rows = [r for r in rows if r.get('collapsedSeries') or ids.get(r['id']) not in hidden]
        if pick:
            rows = self.pick_out(me, pick, rows, ids)
        rows = [series(r) for r in outer(rows)] if kind == 'series' else authors(rows) if kind == 'authors' else shelf(rows)
        if by:
            rows = self.sorted_by(me, kind, by, down, rows, ids)
        if count:
            rows = sorted(rows, key=count, reverse=down)
        return dict({k: v for k, v in got.items() if k not in ('results', 'authors')}, **({'authors': rows} if 'authors' in got and not limit else {}), total=len(rows), limit=limit, page=number,
                    results=rows[number * limit:(number + 1) * limit] if limit else rows)

    def kept(self, me, path, token):
        """The next pages of the same shelf are asked for within seconds."""
        key, now = (me['id'], path), time.time()
        found = self.shelves.get(key)  # other threads clear it at the same time
        if not found or found[0] < now - 10:
            got = self.abs.call('GET', path, token, timeout=120)
            for k in [k for k, v in list(self.shelves.items()) if v[0] < now - 10]:
                self.shelves.pop(k, None)
            self.shelves[key] = time.time(), got
            return got
        return found[1]

    def next_books(self, me, rows, ids, one, nested, token):
        """"Continue series". Audiobookshelf takes another recording of the book just heard for the next one, and offers a book for every
        level of nested series, by the numbers, which the outer ones do not have. Here the next is another book, in the order of the tree."""
        def book(abs_id):
            return self.whole.editions[ids[abs_id]]['book']['id'] if abs_id in ids else abs_id

        def series_of(r):
            x = r['media']['metadata'].get('series')
            return x if isinstance(x, dict) else {}
        names = {series_of(r).get('name') for r in rows}
        if nested:
            rows = [r for r in rows if not self.names_below(series_of(r).get('name')) & names]
        heard, every, out = {book(i) for i in me.get('heard') or {}}, None, []
        for r in rows:
            x = series_of(r)
            s = self.series_named(x.get('name')) if nested else None
            order = self.reading_order(s) if s is not None and self.whole.series[s]['kids'] else {}
            if order or one and book(r['id']) in heard:
                if every is None:
                    every = {s['id']: s['books'] for s in self.kept(me, f"/api/libraries/{self.st.get('library_id')}/series?limit=1000000&minified=1", token)['results']}
                books = sorted(every.get(x.get('id')) or [], key=lambda b: order.get(book(b['id']), len(order)))
                last = max((n for n, b in enumerate(books) if book(b['id']) in heard), default=-1)
                at = self.series_named(x.get('name'))
                numbers = dict(self.whole.series[at]['books']) if at is not None else {}
                r = next(iter(books[last + 1:]), None)
                if r:
                    n = numbers.get(book(r['id']))
                    r = dict(r, media=dict(r['media'], metadata=dict(r['media']['metadata'], series=dict(x, sequence=None if n is None else num(n)))))
            if r:
                out.append(r)
        return out

    def reading_order(self, s):
        """{book: its place in the series, going through the series inside}"""
        out = {}
        for k in [s, *self.below(s)]:
            for b, _ in self.whole.series[k]['books']:
                out.setdefault(b, len(out))
        return out

    # ---------- series inside series ----------
    # Audiobookshelf knows only flat series, told apart by their names. A book gets all the levels, and here they are put into each other again.
    def series_named(self, name):
        """The series of the catalog; of several with this name the one with the most in it."""
        return max(self.whole.series_by_name.get(name, []), key=lambda s: (len(self.whole.series[s]['kids']), len(self.whole.series[s]['books'])), default=None)

    def inner(self, names):
        """Of these series those that are part of another one of them. One whose outer series is not there (a filter has left it out) stands for itself."""
        S, out = self.whole.series, set()
        for name in names:
            same = self.whole.series_by_name.get(name, [])
            if same and all(S[s]['parents'] or not (S[s]['kids'] or S[s]['books']) for s in same) \
                    and any(S[p]['name'] in names for s in same for way in self.ways_up(s) for p in way[:-1] if S[p]['name'] != name):
                out.add(name)
        return out

    def below(self, s):
        out = []
        for k in self.whole.series[s]['kids']:
            out += [k, *(x for x in self.below(k) if x not in out)] if k not in out else []
        return out

    def names_below(self, name):
        s = self.series_named(name)
        return {self.whole.series[k]['name'] for k in self.below(s)} if s is not None else set()

    def ways_up(self, s):
        """All ways from the outermost series to this one: [[series, ...], ...]"""
        up = self.whole.series[s]['parents']
        return [way + [s] for p in up for way in self.ways_up(p)] if up else [[s]]

    def series_paths(self, b):
        """For the page of a book: the names from the outermost series to the one it stands in, and its number there."""
        out = []
        for x in b['series']:
            for way in self.ways_up(x['id']):
                names = [self.whole.series[s]['name'] for s in way]
                if all(names != y['names'] for y in out):
                    out.append(dict(names=names, num=x['num']))
        return [x for x in out if not any(y is not x and y['names'][:len(x['names'])] == x['names'] for y in out)]

    def series_ids(self, token):
        """{name: series in Audiobookshelf}"""
        got = self.kept({'id': ''}, f"/api/libraries/{self.st.get('library_id')}/filterdata", token)
        return {x['name']: x['id'] for x in got.get('series') or []}

    def by_book(self, rows, ids):
        out = {}
        for r in rows:
            if r['id'] in ids:
                out.setdefault(self.whole.editions[ids[r['id']]]['book']['id'], []).append(r)
        return out

    def tree(self, s, rows, names):
        """A series with its books and the series inside; empty ones are left out. rows: cards by the number of the book, several when every recording has its own"""
        x = self.whole.series[s]
        node = dict(id=names.get(x['name']), name=x['name'], items=[], series=[])
        for b, n in x['books']:
            for r in rows.get(b, []):
                media = r['media']
                number = None if n is None else num(n)
                node['items'].append(dict(r, media=dict(media, metadata=dict(media['metadata'], series=dict(id=node['id'], name=x['name'], sequence=number)))))
        node['series'] = [k for k in (self.tree(k, rows, names) for k in x['kids']) if k]
        node['count'] = len({i['id'] for i in self.leaves(node)})
        return node if node['count'] else None

    def whole_tree(self, s, rows, ids, names):
        """The tree with everything that Audiobookshelf has in this series: books put there by hand, books of another series with the same name."""
        node = self.tree(s, self.by_book(rows, ids), names)
        if node:
            have = {i['id'] for i in self.leaves(node)}
            node['items'] += [r for r in rows if r['id'] not in have]
            node['count'] = len({i['id'] for i in self.leaves(node)})
        return node

    def leaves(self, node):
        return node['items'] + [i for k in node['series'] for i in self.leaves(k)]

    def series_page(self, me, x, token):
        """The page of a series that has others inside or is inside of one; null: Audiobookshelf shows it as well."""
        lib = self.st.get('library_id')
        if not self.cat or not lib or x['library'] != lib or not self.st.get('nested_series') or me['type'] == 'guest':
            return None
        names = self.series_ids(token)
        name = next((n for n, i in names.items() if i == x['id']), None)
        s = name and self.series_named(name)
        if not s or not self.whole.series[s]['kids'] and not self.whole.series[s]['parents']:
            return None
        ids = {r['abs_id']: r['id'] for r in self.st.q('select id,abs_id from cards where abs_id is not null') if r['id'] in self.whole.editions}
        chosen = urllib.parse.quote(base64.b64encode(x['id'].encode()).decode())
        rows = self.page(me, {'path': f'/api/libraries/{lib}/items?filter=series.{chosen}&limit=0&minified=1', 'whole': True}, token)['results']
        node = self.whole_tree(s, rows, ids, names)
        if not node:
            return None
        ways = []
        for same in self.whole.series_by_name[name]:
            for way in self.ways_up(same):
                way = [dict(id=names.get(self.whole.series[p]['name']), name=self.whole.series[p]['name']) for p in way[:-1]]
                if way and way not in ways:
                    ways.append(way)
        return dict(tree=node, above=ways)

    def author_series(self, rows, ids, nested):
        """On the page of an author: the outermost series, those with others inside carry their tree."""
        if not nested:
            return rows
        names, out = {r['name']: r['id'] for r in rows}, []
        inner = self.inner(set(names))
        for r in rows:
            if r['name'] in inner:
                continue
            s = self.series_named(r['name'])
            if s is not None and self.whole.series[s]['kids'] and r.get('items'):
                node = self.whole_tree(s, r['items'], ids, names)
                if node and node['series']:
                    r = dict(r, tree=node)
            out.append(r)
        return out

    def fold_up(self, me, rows, ids, once, q, path, token):
        """Series folded into cards: Audiobookshelf folds each level by itself, here the parts go into the outermost series."""
        lib, plain = self.st.get('library_id'), {k: v for k, v in q.items() if k not in ('collapseseries', 'limit', 'page')}
        here = {r['id'] for r in self.kept(me, path + '?' + urllib.parse.urlencode(sorted(plain.items())), token)['results']}  # what the filter lets through
        every = {r['name']: r for r in self.kept(me, f'/api/libraries/{lib}/series?limit=1000000&minified=1', token)['results']}
        hidden, inner, out, seen, moved = self.hidden_for(me), self.inner(set(every)), [], set(), False
        for r in rows:
            c = r.get('collapsedSeries')
            s = self.series_named(c['name']) if c else None
            if s is None:
                out.append(r)
                continue
            name = c['name']
            if name in inner:
                name = next((n for way in self.ways_up(s) if (n := self.whole.series[way[0]]['name']) in every), name)
            if name in seen:
                continue
            seen.add(name)
            if name != c['name']:
                top = every[name]
                left = once([b['id'] for b in top['books'] if b['id'] in here and ids.get(b['id']) not in hidden], str)
                r = dict(r, collapsedSeries=dict(c, id=top['id'], name=name, nameIgnorePrefix=top.get('nameIgnorePrefix') or name, sequence=None, libraryItemIds=left, numBooks=len(left)))
                moved = True
            out.append(r)
        if q.get('sort') == 'media.metadata.title' and moved:
            # the names have changed, and with them the places; whether articles count is a setting of the server, seen from the order it gave
            def title(short):
                def of(r):
                    x, key = r.get('collapsedSeries') or r['media']['metadata'], 'nameIgnorePrefix' if r.get('collapsedSeries') else 'titleIgnorePrefix'
                    text = short and x.get(key) or x.get('name') or x.get('title') or ''
                    return re.sub('[A-Z]+', lambda m: m[0].lower(), text)  # as SQLite does it
                return of

            def wrong(key):
                k = [key(r) for r in rows]
                return sum(a < b if q.get('desc') == '1' else a > b for a, b in zip(k, k[1:]))
            out.sort(key=min(title(False), title(True), key=wrong), reverse=q.get('desc') == '1')
        return out

    def sorted_by(self, me, kind, by, down, rows, ids):
        """In the order of a rating; without one - at the end, by the name."""
        place = ('community', 'book', 'voice').index(by)
        if kind == 'authors':
            marks = self.authors(me)
            value = lambda a: (marks.get(a['name']) or (None, None))[min(place, 1)]  # noqa: E731
        else:
            marks_of = self.marks()

            def value(row):
                books = [b['id'] for b in row.get('books') or []] if kind == 'series' else (row.get('collapsedSeries') or {}).get('libraryItemIds') or [row['id']]
                votes = {}  # a book with several recordings counts once, as on the card
                for i in (ids[b] for b in books if b in ids):
                    if m := marks_of(i)[place]:
                        votes[i if by == 'voice' else self.whole.editions[i]['book']['id']] = round(m, 1)
                return round(sum(votes.values()) / len(votes) + 1e-9, 1) if votes else None  # the number on the card
        order = sorted(((value(r), r) for r in rows), key=lambda p: (p[0] is None, (-p[0] if down else p[0]) if p[0] is not None else 0))
        return [r for _, r in order]

    def active(self, me):
        """For the labels on the cards: what is being downloaded now, and what this person may do."""
        now = dict(self.loading)
        waiting = [i for i in self.waiting() if i not in now][:300]
        rows = self.st.q(f"select id,abs_id,asked_by from items where id in ({','.join(map(str, [*now, *waiting])) or 'null'})")
        ids = {r['id']: r['abs_id'] for r in rows}
        x, here = self.st.get('extras'), self.st.q("select group_concat(id) i from (select id from items where state='audio' order by id)")[0]['i'] or ''
        texts = self.st.q("select group_concat(item) i from (select item from texts where state='here' order by item)")[0]['i'] or ''
        return dict(library_id=self.st.get('library_id'), paused=self.paused, pick=me['type'] != 'guest', admin=me['type'] in ('root', 'admin'), one_card=self.st.get('one_card') and me['type'] != 'guest', can_cancel=[r['abs_id'] for r in rows if self.may_cancel(me, r['asked_by'])], ratings=bool(x['ratings'] and (x['community'] or x['own'])),
                    stops=self.may_list(me)[0] and me['id'] not in self.blocked, stops_common=self.may_list(me)[1], sorts=self.sorts(), can_download=self.may_download(me), can_remove=self.may_remove(me),
                    version=zlib.crc32(f'{here};{texts}'.encode()),  # changes together with the set of downloaded books
                    queue=[ids[i] for i in waiting if i in ids],
                    loading=[dict(item=ids[i], percent=min(99, int(100 * c['done'] / c['total'])) if c['total'] else 0) for i, c in now.items() if i in ids])

    @staticmethod
    def may_download(me):
        """Everybody except guests: the free space set by the administrator is kept in any case."""
        return me['type'] != 'guest'

    @staticmethod
    def may_remove(me):
        return me['type'] in ('root', 'admin')

    def listened(self):
        """Items that somebody listens to now"""
        return {s.get('libraryItemId') for s in self.api('GET', '/api/sessions/open')['sessions'] if (s.get('updatedAt') or 0) / 1000 > time.time() - 300}

    def remove_files(self, me, x):
        """Delete the audio of books from the disk. The cards, ratings and progress stay, as after freeing space."""
        if not self.may_remove(me):
            raise self.Fail('forbidden')
        rows = [(i, abs_id) for i, abs_id, state in self.known(me, x['items']) if state == 'audio']
        busy = self.listened() if rows else set()
        done = [i for i, abs_id in rows if abs_id not in busy]
        for i in done:
            if not self.busy.acquire(timeout=10):
                raise self.Fail('busy')
            self.busy.release()
            for r in self.st.q("select * from items where id=? and state='audio'", i):
                self.evict(r)
        return dict(done=len(done), playing=len(rows) - len(done))

    def want(self, me, x):
        if not self.may_download(me):
            raise self.Fail('forbidden')
        rows = [i for i, _, state in self.known(me, x['items']) if state == 'stub']
        for i in rows:
            self.st.q("update items set asked=?,asked_by=?,night=0,error=null,tries=0,again_at=null where id=? and state='stub' and (asked is null or night=1)", int(time.time()), me['id'], i)
            self.refused.pop(self.st.q('select abs_id from items where id=?', i)[0]['abs_id'], None)
        self.wake.set()
        return dict(done=len(rows), playing=0)

    def may_cancel(self, me, asked_by):
        """The one who asked for the book, and administrators."""
        return me['type'] in ('root', 'admin') or me['type'] != 'guest' and asked_by == me['id']

    def cancel(self, me, x):
        """Out of the queue; what is being downloaded stops and its parts are deleted."""
        done, going = 0, []
        for i, abs_id, state in self.known(me, x['items']):
            r = self.st.q('select asked_by from items where id=?', i)[0]
            if state != 'stub' or not self.may_cancel(me, r['asked_by']):
                continue
            self.refused[abs_id] = time.time()
            self.st.q("update items set asked=null,asked_by=null,auto=0,error=null,again_at=null where id=? and state='stub'", i)
            if c := self.loading.get(i):
                c['cancel'] = True
                going.append(i)
            done += 1
        for _ in range(50):  # the answer comes when it has really stopped
            if not any(i in self.loading for i in going):
                break
            time.sleep(.1)
        for i, _, state in self.known(me, x['items']):
            if state == 'stub' and not self.st.q('select asked from items where id=?', i)[0]['asked']:
                self.clear_parts(only=i)
        self.wake.set()
        return dict(done=done, playing=0)

    # ---------- stop lists ----------
    def list_on(self, owner):
        """The common list and the lists of the listeners are switched on and off separately."""
        return self.st.get('extras')['stops_common' if owner == ALL else 'stops_own']

    def may_list(self, me):
        """(his own list, the common one): what this person may use"""
        return me['type'] != 'guest' and self.list_on(me['id']), me['type'] in ('root', 'admin') and self.list_on(ALL)

    def stops(self, me, lang=None):
        admin = me['type'] in ('root', 'admin')
        rows = {o: [dict(kind=r['kind'], id=r['id'], name=r['name']) for r in self.st.q('select * from stops where owner=? order by kind,name', o)] for o in (me['id'], ALL)}
        have = {r['id'] for r in self.st.q('select id from cards where gone=0')}
        own, common = self.may_list(me)
        return dict(enabled=own or common, own=own, common_on=common, admin=admin, mine=rows[me['id']], common=rows[ALL] if admin else None,
                    hidden=len(self.hidden(me['id']) & have), hidden_common=len(self.hidden(ALL) & have) if admin else None,
                    blocked=me['id'] in self.blocked, busy=self.due.is_set() or self.applying)

    def search(self, q, lang=None):
        """Authors, narrators, genres and books whose name contains every word."""
        words = q.casefold().replace('ё', 'е').split()
        if not self.cat or not words:
            return []
        names = self.tr(lang).get('genres', {})
        genres = {i: names.get(n, n) for i, n in self.whole.genre_names.items()}
        out = []
        for kind, d in (('genre', genres), ('author', self.whole.people), ('narrator', self.whole.readers), ('book', self.books())):
            found = [(not t.startswith(words[0]), n, i) for i, n in d.items() if all(w in (t := n.casefold().replace('ё', 'е')) for w in words)]
            out += [dict(kind=kind, id=i, name=n) for _, n, i in sorted(found)[:8]]
        return out

    def stop(self, me, x):
        if not self.may_list(me)[bool(x.get('common'))]:
            raise self.Fail('forbidden')
        owner, kind, i = ALL if x.get('common') else me['id'], x['kind'], int(x['id'])
        if kind not in KINDS:
            raise self.Fail('internal')
        if x['on']:
            if not self.cat:
                raise self.Fail('no_catalog')
            name = {'genre': self.whole.genre_names, 'author': self.whole.people, 'narrator': self.whole.readers, 'book': self.books()}[kind].get(i)
            if name is None:
                raise self.Fail('not_found')
            if kind == 'genre':
                name = self.tr(x.get('lang')).get('genres', {}).get(name, name)
            self.st.q('insert or replace into stops values (?,?,?,?)', owner, kind, i, name)
        else:
            self.st.q('delete from stops where owner=? and kind=? and id=?', owner, kind, i)
        self.due.set()
        return self.stops(me)

    def books(self):
        return {e['book']['id']: e['book']['title'] for e in self.whole.editions.values()}

    def hide(self, me, x):
        """Put the books themselves, their authors, their narrators and named genres ("genre:7") on the listener's own list, the common one or both.
        Answers which items this hides from him, and how many from the listeners."""
        kinds, owners = set(x['kinds']), [ALL if common else me['id'] for common in sorted({bool(c) for c in x.get('common', [False])})]
        if me['id'] in self.blocked and me['id'] in owners or not all(self.may_list(me)[o == ALL] for o in owners):
            raise self.Fail('forbidden')
        genres = {int(k[6:]) for k in kinds if k.startswith('genre:') and k[6:].isdigit()}
        if not owners or not kinds or kinds - {'book', 'author', 'narrator'} - {f'genre:{g}' for g in genres} or genres - set(self.whole.genre_names if self.cat else ()):
            raise self.Fail('internal')
        before = {o: self.hidden(o) for o in owners}
        for i, _, _ in self.known(me, x['items']):
            e = self.whole.editions[i]
            b = e['book']
            rows = [('book', b['id'], b['title'])] * ('book' in kinds) + [('author', a, self.whole.people[a]) for a in b['authors'] if 'author' in kinds] \
                + [('narrator', n, self.whole.readers[n]) for n in e['reader_ids'] if 'narrator' in kinds] + [('genre', g, name) for g, name in self.genres_of(b, self.tr()) if g in genres]
            for row in rows:
                for o in owners:
                    self.st.q('insert or replace into stops values (?,?,?,?)', o, *row)
        here = self.st.q('select id,abs_id from cards where abs_id is not null')
        fresh = {o: self.hidden(o) - before[o] for o in owners}
        new = {o: [r['abs_id'] for r in here if r['id'] in fresh[o]] for o in owners}
        self.due.set()
        return dict(mine=new.get(me['id'], []), common=len(new.get(ALL, [])))

    def hidden(self, owner):
        """Recordings that a stop list hides. Someone is hidden with a book only when nobody else made it."""
        s = {k: set() for k in KINDS}
        for r in self.st.q('select kind,id from stops where owner=?', owner) if self.list_on(owner) else []:
            s[r['kind']].add(r['id'])
        if not self.cat or not any(s.values()):
            return set()
        out = set()
        for i, e in self.whole.editions.items():
            b = e['book']
            if b['id'] in s['book'] or any(g in s['genre'] for link in b['links'] for g in link) \
                    or b['authors'] and s['author'].issuperset(b['authors']) or e['reader_ids'] and s['narrator'].issuperset(e['reader_ids']):
                out.add(i)
        return out

    def stop_tag(self, owner):
        tags = self.st.get('stop_tags')
        if owner not in tags:
            tr = self.tr()
            n = 1 + max([x['n'] for x in tags.values()], default=0)
            tags[owner] = dict(n=n, tag=tr['stop_tag_all'] if owner == ALL else tr['stop_tag'].format(n=n))
            self.st.set('stop_tags', tags)
        return tags[owner]['tag']

    def stop_owners(self):
        return [r['owner'] for r in self.st.q('select distinct owner from stops') if self.list_on(r['owner'])] if not self.released else []

    def stop_map(self):
        """{recording: its hidden tags}"""
        out = {}
        for o in self.stop_owners():
            tag = self.stop_tag(o)
            for i in self.hidden(o):
                out.setdefault(i, []).append(tag)
        return {i: json.dumps(sorted(t), ensure_ascii=False) for i, t in out.items()}

    def key_owner(self):
        if not self.st.get('key_id'):
            self.st.set('key_id', self.api('GET', '/api/me', main=True)['id'])
        return self.st.get('key_id')

    def ensure_worker(self):
        """The module's key belongs to a person. When this person hides books, the key stops seeing them too,
        so the module goes on with a user of its own."""
        if self.st.get('work_key') or self.key_owner() not in self.stop_owners():
            return
        users = self.api('GET', '/api/users', main=True)['users']
        worker = next((u for u in users if u['username'] == WORKER), None)
        if not worker:
            made = self.api('POST', '/api/users', {'username': WORKER, 'password': secrets.token_urlsafe(32), 'type': 'admin', 'isActive': True}, main=True)
            worker = made['user']
        rights = ('download', 'update', 'delete', 'upload', 'accessAllLibraries', 'accessAllTags', 'accessExplicitContent')
        self.api('PATCH', f"/api/users/{worker['id']}", {'isActive': True, 'permissions': dict.fromkeys(rights, True)}, main=True)  # an administrator may not delete by default
        key = self.api('POST', '/api/api-keys', {'name': self.tr()['key_name'] + ' 2', 'userId': worker['id'], 'isActive': True}, main=True)
        self.made_key(key)
        self.st.set('work_key', key['apiKey']['apiKey'])

    def apply_stops(self):
        self.ensure_worker()
        want = self.stop_map()
        rows = [r for r in self.st.q('select id,abs_id,stop from cards where abs_id is not null') if r['stop'] != want.get(r['id'], '[]')]
        tr, ours = self.tr(), {x['tag'] for x in self.st.get('stop_tags').values()}
        for n in range(0, len(rows), 50):
            part = {r['abs_id']: r for r in rows[n:n + 50]}
            with self.busy:
                got = self.api('POST', '/api/items/batch/get', {'libraryItemIds': list(part)})['libraryItems']
                body = []
                for x in got:
                    r = part[x['id']]
                    keep = [t for t in x['media'].get('tags') or [] if t not in ours]
                    body.append({'id': x['id'], 'mediaPayload': {'tags': keep + json.loads(want.get(r['id'], '[]'))}})
                if body:
                    self.api('POST', '/api/items/batch/update', body, timeout=600)
                for x in got:
                    i = part[x['id']]['id']
                    self.st.q(f"update {'items' if i > 0 else 'own'} set stop=? where id=?", want.get(i, '[]'), i)
                    if i > 0:  # what lies beside a book of one's own is not the module's
                        self.write_meta(i, tr)
        self.sync_users()

    released = False

    def release(self):
        """Take the tags off books and listeners; the lists stay and work again after a new installation."""
        self.released = True
        self.apply_stops()

    def sync_users(self):
        """Give every listener exactly the hidden tags of his own list; other restrictions stay as they were."""
        ours = {x['tag'] for x in self.st.get('stop_tags').values()}
        owners = self.stop_owners()
        left = [r['u'] for r in self.st.q('select owner u from stops union select user from ratings union select owner from mains union select user from wishes') if r['u'] != ALL]
        if not ours and not owners and not left:
            return
        users, blocked = self.api('GET', '/api/users', main=True)['users'], set()
        for u in users:
            if u['username'] == WORKER:
                continue
            want = [self.stop_tag(o) for o in owners if o == u['id'] or o == ALL and u['type'] not in ('root', 'admin')]
            p, tags = u.get('permissions') or {}, u.get('itemTagsSelected') or (u.get('permissions') or {}).get('itemTagsSelected') or []
            if not p.get('accessAllTags') and not p.get('selectedTagsNotAccessible'):  # may see only chosen tags: nothing can be added to that
                if want:
                    blocked.add(u['id'])
                continue
            keep = [] if p.get('accessAllTags') else [t for t in tags if t not in ours]
            new = keep + sorted(want)
            if new == ([] if p.get('accessAllTags') else tags):
                continue
            try:
                self.api('PATCH', f"/api/users/{u['id']}", {'permissions': {'accessAllTags': not new, 'selectedTagsNotAccessible': bool(new), 'itemTagsSelected': new}}, main=True)
            except (self.Fail, urllib.error.HTTPError) as x:
                log.warning('stop list of %s: %s', u['username'], x)
                blocked.add(u['id'])
        self.blocked = blocked
        ids = {u['id'] for u in users}
        for u in left:
            if u not in ids:  # the user was deleted
                self.st.q('delete from stops where owner=?', u)
                self.st.q('delete from ratings where user=?', u)
                self.st.q('delete from wishes where user=?', u)
                self.st.q('delete from wish_items where user=?', u)
                self.st.q('delete from mains where owner=?', u)

    def apply_texts(self, books):
        """New averages go into the descriptions."""
        tr = self.tr()
        for r in self.st.q('select id,abs_id from items where abs_id is not null and gone=0'):
            e = self.cat.editions.get(r['id']) if self.cat else None
            if e and e['book']['id'] in books:
                with self.busy:
                    self.write_meta(r['id'], tr)
                    try:
                        self.api('POST', f"/api/items/{r['abs_id']}/scan", timeout=600)
                    except urllib.error.HTTPError as x:  # deleted in Audiobookshelf; the other books get theirs all the same
                        log.info('%s: no new description: %s', r['id'], x)
                        self.settle_at = 0

    def personal_loop(self):
        self.due.set()
        while True:
            due, books = self.due.wait(60), set()
            if due:
                time.sleep(.5)  # several clicks in a row
            try:
                if not self.st.get('key') or not self.st.get('library_id') or not self.cat or not self.supported():
                    time.sleep(5)
                    continue
                due = due or self.due.is_set()
                self.applying = due
                self.due.clear()
                books, self.texts_due = self.texts_due, set()
                if due:
                    self.apply_stops()
                    self.apply_texts(books)
                else:
                    self.sync_users()  # somebody may have added a listener
            except Exception as x:
                log.warning('stop lists and ratings: %s', x, exc_info=not isinstance(x, (self.Fail, OSError)))
                self.texts_due |= books
                time.sleep(20)
                if due:
                    self.due.set()
            finally:
                self.applying = False
