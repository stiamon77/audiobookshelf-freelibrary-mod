"""What belongs to each listener: ratings and stop lists.

A stop list works through Audiobookshelf's own permissions, so it holds in every app: books get a tag that
belongs to one person, and that person is not allowed to see books with this tag. Administrators may also
keep a common list, which hides books from everybody who is not an administrator.
"""
import json
import logging
import secrets
import time
import urllib.error
import urllib.parse
import zlib

log = logging.getLogger('freelib')
ALL = '*'  # owner of the common stop list
KINDS = ('genre', 'author', 'narrator', 'book')
WORKER = 'free-library'
TABLES = '''
    create table if not exists ratings (user text, kind text, id integer, value integer, at integer, primary key (user, kind, id));
    create table if not exists stops (owner text, kind text, id integer, name text, primary key (owner, kind, id));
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
        r = self.st.q('select id from items where abs_id=?', abs_id)
        e = self.cat.editions.get(r[0]['id']) if r and self.cat else None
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
        row = self.st.q('select state,error,asked,asked_by from items where id=?', i)[0]
        waiting, now = [x for x in self.waiting() if x not in self.loading], self.loading.get(i)
        state = 'audio' if row['state'] == 'audio' else 'loading' if now else 'queued' if i in waiting else 'stub'

        def mark(kind, target):
            mine = self.st.q('select value from ratings where user=? and kind=? and id=?', me['id'], kind, target)
            a = self.average(kind, target)
            return dict(mine=mine[0]['value'] if mine else 0, average=round(a[0], 1) if a else None, votes=a[1] if a else 0)
        hide = [dict(kind='book', id=b['id'], name=b['title'])] + [dict(kind='author', id=a, name=self.cat.people[a]) for a in b['authors'][:5]] \
            + [dict(kind='narrator', id=n, name=self.cat.readers[n]) for n in e['reader_ids'][:5]] \
            + [dict(kind='genre', id=g, name=name) for g, name in self.genres_of(b, tr)]
        return dict(
            state=state, place=waiting.index(i) + 1 if state == 'queued' else 0,
            current=self.now(now) if state == 'loading' else None, error=row['error'] if state == 'stub' else None,
            size=round((self.st.q('select sum(size) s from files where item=?', i)[0]['s'] if state == 'audio' else 0) or self.cat.size(e)),
            can_cancel=state in ('loading', 'queued') and self.may_cancel(me, row['asked_by']), can_download=self.may_download(me), can_remove=self.may_remove(me),
            community=dict(rating=round(rated[0], 1), votes=rated[1]) if (rated := x['ratings'] and x['community'] and self.cat.rating(e)) else None,
            book=mark('book', b['id']) if x['ratings'] and x['own'] else None, voice=mark('voice', i) if x['ratings'] and x['own'] else None,
            hide=hide if any(self.may_list(me)) else [])

    def authors(self, me):
        """{author: average of his books in the library, by the community and by this server}. A book counts once, whoever reads it."""
        x, own, out = self.st.get('extras'), {}, {}
        if not self.cat or me['type'] == 'guest' or not x['ratings']:
            return {}
        if x['own']:
            own = {r['id']: r['a'] for r in self.st.q("select id,avg(value) a from ratings where kind='book' group by id")}
        books = {}
        for r in self.st.q('select id from items where gone=0'):
            if e := self.cat.editions.get(r['id']):
                books[e['book']['id']] = e
        for b, e in books.items():
            site = self.cat.rating(e) if x['community'] else None
            for a in e['book']['authors']:
                marks = out.setdefault(self.cat.people[a], ([], []))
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
        readers = {i: set(self.cat.editions[i]['reader_ids']) for i in votes if i in self.cat.editions}

        def of(i):
            mine = set(self.cat.editions[i]['reader_ids'])
            all_ = [v for j, theirs in readers.items() if j == i or mine & theirs for v in votes[j]]
            return dict(average=round(sum(all_) / len(all_), 1), votes=len(all_)) if all_ else None
        return of if x['ratings'] and x['own'] else None

    def voices(self, me, abs_id):
        """All recordings of the same book that this listener may see; the asked one comes first."""
        try:
            i, e = self.item(me, abs_id)
        except self.Fail:
            return []
        ids = {r['id']: r['abs_id'] for r in self.st.q('select id,abs_id from items where gone=0 and abs_id is not null')}
        out = [x for x, y in self.cat.editions.items() if y['book']['id'] == e['book']['id'] and x in ids]
        if self.st.get('extras')['stops']:
            hidden = self.hidden(me['id']) | (set() if me['type'] in ('root', 'admin') else self.hidden(ALL))
            out = [x for x in out if x not in hidden]
        p = me.get('permissions') or {}
        if len(out) > 1 and not p.get('accessAllTags'):  # restrictions set by an administrator
            chosen = set(me.get('itemTagsSelected') or p.get('itemTagsSelected') or [])
            tags = {x['id']: set(x['media'].get('tags') or []) for x in self.api('POST', '/api/items/batch/get', {'libraryItemIds': [ids[x] for x in out]})['libraryItems']}
            deny = p.get('selectedTagsNotAccessible')
            out = [x for x in out if bool(tags.get(ids[x], set()) & chosen) != bool(deny)]
        E = self.cat.editions
        out.sort(key=lambda x: (x != i, E[x]['code'] != e['code'], ', '.join(E[x]['readers'])))
        langs, rating = self.tr().get('langs', {}), self.narrator_ratings()
        return [dict(item=ids[x], rating=rating and rating(x), rated=bool(rating), narrators=E[x]['readers'], seconds=E[x]['seconds'], lang=langs.get(E[x]['code'], E[x]['lang']) if E[x]['code'] != e['code'] or x == i else None)
                for x in out]

    def genres_of(self, b, tr):
        """[(genre, its name)] of a book, the narrower ones first"""
        names = tr.get('genres', {})
        return [(g, names.get(self.cat.genre_names[g], self.cat.genre_names[g])) for g in dict.fromkeys(g for link in b['links'] for g in reversed(link) if g)]

    def known(self, me, abs_ids, limit=200):
        """[(recording, abs item, state)] of the asked items that belong to the module"""
        p = me.get('permissions') or {}
        mine = p.get('accessAllLibraries') or self.st.get('library_id') in (me.get('librariesAccessible') or p.get('librariesAccessible') or [])
        if me['type'] == 'guest' or not mine or not self.cat:
            return []
        asked = [str(i) for i in abs_ids][:limit]
        rows = self.st.q(f"select id,abs_id,state from items where abs_id in ({','.join('?' * len(asked))})", *asked)
        return [(r['id'], r['abs_id'], r['state']) for r in rows if r['id'] in self.cat.editions]

    def cards(self, me, x):
        """{abs item: ratings (community, the book and the recording on this server), is the audio here, its size, whom and what a stop list can take} for the cards on the screen"""
        out, tr = {}, self.tr()
        marks_of = self.marks()
        rows = self.known(me, x['items'])
        disk = {r['item']: r['s'] for r in self.st.q(f"select item,sum(size) s from files where item in ({','.join(str(i) for i, _, state in rows if state == 'audio') or 'null'}) group by item")}
        for i, abs_id, state in rows:
            e, marks = self.cat.editions[i], marks_of(i)
            out[abs_id] = dict(book=e['book']['id'], rating=[round(x, 1) if x else None for x in marks], audio=state == 'audio', size=round(disk.get(i) or self.cat.size(e)),
                               narrators=[self.cat.readers[n] for n in e['reader_ids'][:5]], genres=self.genres_of(e['book'], tr))
        return out

    def marks(self):
        """recording -> its ratings: community, the book and the recording on this server; None where there is none"""
        x = self.st.get('extras')
        own = {(r['kind'], r['id']): r['a'] for r in self.st.q('select kind,id,avg(value) a from ratings group by kind,id')} if x['ratings'] and x['own'] else {}

        def of(i):
            e = self.cat.editions[i]
            site = self.cat.rating(e) if x['ratings'] and x['community'] else None
            return site and site[0], own.get(('book', e['book']['id'])), own.get(('voice', i))
        return of

    def sorts(self):
        """Ratings the shelf can be sorted by"""
        x = self.st.get('extras')
        return ['community'] * bool(x['ratings'] and x['community']) + ['book', 'voice'] * bool(x['ratings'] and x['own'])

    def shelf(self, me, x, token):
        """A page of the shelf in the order of a rating. Audiobookshelf itself cannot sort by it, so the whole shelf is asked for
        on behalf of the listener, with his filters and rights, and put in order here. Without a rating - at the end, by the name."""
        kind, q = x['type'], dict(urllib.parse.parse_qsl(x['query']))
        by, down = q.pop('sort').partition('.')[2], q.pop('desc', '1') == '1'
        if kind not in ('items', 'series', 'authors') or by not in ('community', 'book', 'voice') or not self.cat or not self.st.get('library_id'):
            raise self.Fail('internal')
        limit, page = max(0, int(q.pop('limit', 0))), max(0, int(q.pop('page', 0)))
        q['sort'] = 'media.metadata.title' if kind == 'items' else 'name'
        if kind == 'series':
            q['limit'] = 1000000  # for series no limit means none of them
        key, now = (me['id'], kind, json.dumps(q, sort_keys=True)), time.time()
        kept = self.shelves.get(key)
        if not kept or kept[0] < now - 10:  # the next pages of the same shelf come within seconds
            got = self.abs.call('GET', f"/api/libraries/{self.st.get('library_id')}/{kind}?{urllib.parse.urlencode(q)}", token, timeout=120)
            for k in [k for k, v in self.shelves.items() if v[0] < now - 10]:
                self.shelves.pop(k, None)
            kept = self.shelves[key] = (now, got.get('results') or got.get('authors') or [])
        rows, place = kept[1], ('community', 'book', 'voice').index(by)
        if kind == 'authors':
            marks = self.authors(me)
            value = lambda a: (marks.get(a['name']) or (None, None))[min(place, 1)]  # noqa: E731
        else:
            ids, marks_of = {r['abs_id']: r['id'] for r in self.st.q('select id,abs_id from items where abs_id is not null') if r['id'] in self.cat.editions}, self.marks()

            def value(row):
                books = [b['id'] for b in row.get('books') or []] if kind == 'series' else (row.get('collapsedSeries') or {}).get('libraryItemIds') or [row['id']]
                votes = {}  # a book with several recordings counts once, as on the card
                for i in (ids[b] for b in books if b in ids):
                    if m := marks_of(i)[place]:
                        votes[i if by == 'voice' else self.cat.editions[i]['book']['id']] = round(m, 1)
                return round(sum(votes.values()) / len(votes) + 1e-9, 1) if votes else None  # the number on the card
        order = sorted(((value(r), r) for r in rows), key=lambda p: (p[0] is None, (-p[0] if down else p[0]) if p[0] is not None else 0))
        out = [r for _, r in order]
        return dict(results=out[page * limit:(page + 1) * limit] if limit else out, total=len(out))

    def active(self, me):
        """For the labels on the cards: what is being downloaded now, and what this person may do."""
        now = dict(self.loading)
        waiting = [i for i in self.waiting() if i not in now][:300]
        rows = self.st.q(f"select id,abs_id,asked_by from items where id in ({','.join(map(str, [*now, *waiting])) or 'null'})")
        ids = {r['id']: r['abs_id'] for r in rows}
        x, here = self.st.get('extras'), self.st.q("select group_concat(id) i from (select id from items where state='audio' order by id)")[0]['i'] or ''
        return dict(library_id=self.st.get('library_id'), admin=me['type'] in ('root', 'admin'), can_cancel=[r['abs_id'] for r in rows if self.may_cancel(me, r['asked_by'])], ratings=bool(x['ratings'] and (x['community'] or x['own'])),
                    stops=self.may_list(me)[0] and me['id'] not in self.blocked, stops_common=self.may_list(me)[1], sorts=self.sorts(), can_download=self.may_download(me), can_remove=self.may_remove(me),
                    version=zlib.crc32(here.encode()),  # changes together with the set of downloaded books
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
            self.st.q("update items set asked=?,asked_by=?,error=null where id=? and state='stub' and asked is null", int(time.time()), me['id'], i)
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
            self.st.q("update items set asked=null,asked_by=null,auto=0,error=null where id=? and state='stub'", i)
            if c := self.loading.get(i):
                c['cancel'] = True
                going.append(i)
            done += 1
        for _ in range(50):  # the answer comes when it has really stopped
            if not any(i in self.loading for i in going):
                break
            time.sleep(.1)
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
        have = {r['id'] for r in self.st.q('select id from items where gone=0')}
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
        genres = {i: names.get(n, n) for i, n in self.cat.genre_names.items()}
        out = []
        for kind, d in (('genre', genres), ('author', self.cat.people), ('narrator', self.cat.readers), ('book', self.books())):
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
            name = {'genre': self.cat.genre_names, 'author': self.cat.people, 'narrator': self.cat.readers, 'book': self.books()}[kind].get(i)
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
        return {e['book']['id']: e['book']['title'] for e in self.cat.editions.values()}

    def hide(self, me, x):
        """Put the books themselves, their authors, their narrators and named genres ("genre:7") on the listener's own list, the common one or both.
        Answers which items this hides from him, and how many from the listeners."""
        kinds, owners = set(x['kinds']), [ALL if common else me['id'] for common in sorted({bool(c) for c in x.get('common', [False])})]
        if me['id'] in self.blocked and me['id'] in owners or not all(self.may_list(me)[o == ALL] for o in owners):
            raise self.Fail('forbidden')
        genres = {int(k[6:]) for k in kinds if k.startswith('genre:') and k[6:].isdigit()}
        if not owners or not kinds or kinds - {'book', 'author', 'narrator'} - {f'genre:{g}' for g in genres} or genres - set(self.cat.genre_names if self.cat else ()):
            raise self.Fail('internal')
        before = {o: self.hidden(o) for o in owners}
        for i, _, _ in self.known(me, x['items']):
            e = self.cat.editions[i]
            b = e['book']
            rows = [('book', b['id'], b['title'])] * ('book' in kinds) + [('author', a, self.cat.people[a]) for a in b['authors'] if 'author' in kinds] \
                + [('narrator', n, self.cat.readers[n]) for n in e['reader_ids'] if 'narrator' in kinds] + [('genre', g, name) for g, name in self.genres_of(b, self.tr()) if g in genres]
            for row in rows:
                for o in owners:
                    self.st.q('insert or replace into stops values (?,?,?,?)', o, *row)
        here = self.st.q('select id,abs_id from items where gone=0 and abs_id is not null')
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
        for i, e in self.cat.editions.items():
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
        rows = [r for r in self.st.q('select id,abs_id,stop from items where abs_id is not null') if r['stop'] != want.get(r['id'], '[]')]
        tr = self.tr()
        for n in range(0, len(rows), 50):
            part = {r['abs_id']: r for r in rows[n:n + 50]}
            with self.busy:
                got = self.api('POST', '/api/items/batch/get', {'libraryItemIds': list(part)})['libraryItems']
                body = []
                for x in got:
                    r = part[x['id']]
                    keep = [t for t in x['media'].get('tags') or [] if t not in json.loads(r['stop'])]
                    body.append({'id': x['id'], 'mediaPayload': {'tags': keep + json.loads(want.get(r['id'], '[]'))}})
                if body:
                    self.api('POST', '/api/items/batch/update', body, timeout=600)
                for x in got:
                    i = part[x['id']]['id']
                    self.st.q('update items set stop=? where id=?', want.get(i, '[]'), i)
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
        if not ours and not owners:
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
        for r in self.st.q('select owner u from stops union select user from ratings'):
            if r['u'] != ALL and r['u'] not in ids:  # the user was deleted
                self.st.q('delete from stops where owner=?', r['u'])
                self.st.q('delete from ratings where user=?', r['u'])

    def apply_texts(self, books):
        """New averages go into the descriptions."""
        tr = self.tr()
        for r in self.st.q('select id,abs_id from items where abs_id is not null and gone=0'):
            e = self.cat.editions.get(r['id']) if self.cat else None
            if e and e['book']['id'] in books:
                with self.busy:
                    self.write_meta(r['id'], tr)
                    self.api('POST', f"/api/items/{r['abs_id']}/scan", timeout=600)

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
