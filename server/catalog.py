"""Reading a catalog file (SQLite) and deciding which recordings are wanted."""
import hashlib
import json
import re
import sqlite3

NEEDED = {
    'meta': 'key value', 'books': 'id title subtitle first_publish_year description', 'langs': 'id name code',
    'editions': 'id book_id format_type duration_seconds bitrate_kbps lang_id', 'people': 'id first_name last_name',
    'book_people': 'id book_id person_id role_id', 'edition_people': 'id edition_id person_id role_id',
    'series': 'id name', 'series_items': 'id series_id book_id child_series_id sort_order series_number',
    'genres': 'id parent_id name', 'book_genres': 'id book_id genre_id', 'labels': 'id name',
    'entity_labels': 'id label_id entity_type entity_id', 'ratings': 'id entity_type entity_id roles_id rating votes_count source',
    'book_resources': 'id edition_id source_name external_id item_no part_no out_api out_api_essence',
    'files': 'id edition_id file_path sort_order title duration_seconds file_size_bytes',
}
FORMATS = {'1'}
NARRATOR, TRANSLATOR = 3, 4
TEXTS = ('.epub', '.pdf', '.mobi', '.azw3', '.cbz', '.cbr')  # what Audiobookshelf can open
COVER = r'covers/[\w./-]{1,200}\.(?:jpe?g|png|webp)'
MARK = '\u2063'  # an invisible sign: our page shows ratings elsewhere and leaves these lines out of the description


def rank(n):
    """Numbers go by size, then what is not a number, as text, then the empty ones."""
    try:
        return (2, 0, '') if n is None else (0, float(n), '')
    except ValueError:
        return 1, 0, str(n)


class BadCatalog(Exception):
    def __init__(self, code, **params):
        super().__init__(code)
        self.code, self.params = code, params


def person(row):
    return ' '.join(x for x in (row['first_name'], row['last_name']) if x).strip()


def is_text(name):
    return name.lower().endswith(TEXTS)


def num(x):
    s = str(x)
    return re.sub(r'\.?0+$', '', s) if '.' in s else s


def for_adults(limit):
    """An age such as "18+", 18 or "R18": is the book for adults only?"""
    age = re.search(r'\d+', str(limit or ''))
    return bool(age) and int(age[0]) >= 18


class Catalog:
    def __init__(self, path):
        try:
            with open(path, 'rb') as f:
                if f.read(16) != b'SQLite format 3\0':
                    raise BadCatalog('not_a_database')
            db = sqlite3.connect(f'file:{path}?mode=ro&immutable=1', uri=True)
            db.row_factory = sqlite3.Row
            db.execute('pragma trusted_schema=off')
            if db.execute('pragma quick_check').fetchone()[0] != 'ok':
                raise BadCatalog('database_damaged')
            self._check(db)
            self._load(db)
            db.close()
        except (sqlite3.DatabaseError, OSError, UnicodeDecodeError) as x:
            raise BadCatalog('database_damaged') from x

    def _check(self, db):
        tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
        for table, columns in NEEDED.items():
            have = {r[1] for r in db.execute(f'pragma table_info("{table}")')} if table in tables else set()
            missing = set(columns.split()) - have
            if missing:
                raise BadCatalog('wrong_structure', what=f"{table}: {', '.join(sorted(missing))}")
        self.meta = {r['key']: r['value'] for r in db.execute('select key,value from meta')}
        if self.meta.get('format') not in FORMATS:
            raise BadCatalog('newer_format')
        if not self.meta.get('source_id') or not self.meta.get('version'):
            raise BadCatalog('wrong_structure', what='meta: source_id, version')

    def _load(self, db):
        q = db.execute
        covers = self._covers(q)
        books = {b['id']: dict(id=b['id'], title=b['title'], subtitle=b['subtitle'], year=b['first_publish_year'], cover=covers.get(('book', b['id'])),
                               description=b['description'], authors=[], series=[], links=[], ratings={},
                               adult=for_adults(b['age_limit']) if 'age_limit' in b.keys() else False) for b in q('select * from books')}
        E = self.editions = {}
        for e in q("select e.id,e.book_id,e.duration_seconds,e.bitrate_kbps,l.name lang,l.code from editions e "
                   "left join langs l on l.id=e.lang_id where e.format_type='audio' order by e.id"):
            if e['book_id'] in books:
                E[e['id']] = dict(id=e['id'], book=books[e['book_id']], seconds=e['duration_seconds'], kbps=e['bitrate_kbps'],
                                  lang=e['lang'], code=(e['code'] or '').upper(), readers=[], reader_ids=[], translators=[], labels=[], files=[],
                                  publisher=None, magnets=[], kind='audio', text=None, cover=covers.get(('edition', e['id'])))
        self._texts(db, books, covers)
        self.people, self.readers = {}, {}
        for r in q('select x.book_id b,p.id,p.first_name,p.last_name from book_people x join people p on p.id=x.person_id '
                   'where x.role_id in (1,2) order by x.role_id,x.id'):
            if r['b'] in books and r['id'] not in books[r['b']]['authors']:
                books[r['b']]['authors'].append(r['id'])
                self.people[r['id']] = person(r)
        for r in q('select x.edition_id e,x.role_id r,p.id,p.first_name,p.last_name from edition_people x join people p on p.id=x.person_id order by x.id'):
            if r['e'] in E and r['r'] in (NARRATOR, TRANSLATOR):
                E[r['e']]['readers' if r['r'] == NARRATOR else 'translators'].append(person(r))
                if r['r'] == NARRATOR:
                    E[r['e']]['reader_ids'].append(r['id'])
                    self.readers[r['id']] = person(r)
        self.series = self._series(q, books)
        self.series_by_name = {}  # Audiobookshelf makes one series of all those with the same name
        for s, x in self.series.items():
            self.series_by_name.setdefault(x['name'], []).append(s)
        self._genres(q, books)
        for r in q("select x.entity_id e,l.name from entity_labels x join labels l on l.id=x.label_id where x.entity_type='edition' order by x.id"):
            if r['e'] in E:
                E[r['e']]['labels'].append(r['name'])
        for r in q("select entity_id b,source,rating,votes_count v from ratings where entity_type='book' and roles_id=0 and rating is not null"):
            if r['b'] in books:
                books[r['b']]['ratings'][r['source']] = (float(r['rating']), r['v'] or 0)
        for r in q("select edition_id e,source_name s,external_id x,item_no i,part_no p,out_api o,out_api_essence j from book_resources "
                   "where source_name in ('magnet','magnet_internal','librivox') and edition_id is not null order by part_no,id"):
            if r['e'] not in E:
                continue
            if r['s'] == 'librivox':
                E[r['e']]['publisher'] = None if r['e'] in self.text_ids else 'LibriVox'
            elif r['o'] and not self._replaced(r['j']):
                E[r['e']]['magnets'].append(dict(link=r['o'], part=r['p'], own=r['s'] == 'magnet_internal'))
        for f in q('select edition_id e,file_path,title,duration_seconds s,file_size_bytes size from files order by edition_id,sort_order,id'):
            if f['e'] in E and f['e'] not in self.text_ids and f['file_path']:
                E[f['e']]['files'].append(dict(name=f['file_path'].replace('\\', '/').rsplit('/', 1)[-1], title=f['title'], sec=f['s'], size=f['size']))

    @staticmethod
    def _covers(q):
        """{(what, id): path inside the covers folder}. The path comes from a file made elsewhere, so only a plain one is taken."""
        out = {}
        for what, table in (('book', 'books'), ('edition', 'editions')):
            if any(r[1] == 'cover_path' for r in q(f'pragma table_info({table})')):
                for r in q(f'select id,cover_path c from {table} where cover_path is not null'):
                    if re.fullmatch(COVER, r['c']) and '..' not in r['c']:
                        out[what, r['id']] = r['c']
        return out

    def _texts(self, db, books, covers):
        """Texts, editions of the format "ebook" or "text". A recording gets the one in its own language; where there is no recording in
        the language, the text is a card of its own. A text is an edition like a recording and has a link of its own, wherever its file lies.
        sources: ordinary links, the module does not use them; an add-on may."""
        q, E = db.execute, self.editions
        pages = 'e.page_count' if any(r[1] == 'page_count' for r in q('pragma table_info(editions)')) else 'null'
        size = {r['e']: r['s'] for r in q('select edition_id e,sum(file_size_bytes) s from files group by edition_id')}
        name = {r['e']: r['f'].replace('\\', '/').rsplit('/', 1)[-1] for r in q('select edition_id e,file_path f from files where file_path is not null')}
        T = {e['id']: dict(id=e['id'], book=e['book_id'], code=(e['code'] or '').upper(), lang=e['lang'], pages=e['p'], size=size.get(e['id']), name=name.get(e['id']), sources=[], magnets=[]) for e in q(
            f"select e.id,e.book_id,{pages} p,l.name lang,l.code from editions e left join langs l on l.id=e.lang_id where e.format_type in ('ebook','text') order by e.id") if e['book_id'] in books}
        self.text_ids = set(T)
        for r in q("select edition_id e,source_name s,external_id x,out_api o,out_api_essence j from book_resources where edition_id is not null order by source_name='magnet_internal' desc,part_no,id"):
            if r['e'] in T and not self._replaced(r['j']):
                if re.match(r'https?://', r['o'] or ''):
                    T[r['e']]['sources'].append(dict(url=r['o']))
                elif r['s'] in ('magnet', 'magnet_internal') and r['o']:
                    T[r['e']]['magnets'].append(dict(link=r['o'], part=None, own=r['s'] == 'magnet_internal'))
        first = {}
        for t in T.values():
            first.setdefault((t['book'], t['code']), t)
        heard = set()
        for e in E.values():
            key = e['book']['id'], e['code']
            e['text'] = first.get(key)
            heard.add(key)
        for key, t in first.items():
            if key not in heard:
                E[t['id']] = dict(id=t['id'], book=books[t['book']], seconds=None, kbps=None, lang=t['lang'], code=t['code'], readers=[], reader_ids=[], translators=[], labels=[],
                                  files=[], publisher=None, magnets=[], kind='text', text=t, cover=covers.get(('edition', t['id'])))

    @staticmethod
    def _replaced(essence):
        try:
            return bool(json.loads(essence or '{}').get('replaced_at'))
        except (ValueError, AttributeError):
            return False

    @staticmethod
    def _series(q, books):
        """Books get their series; the answer is the tree itself: {series: its name, the series it belongs to, its parts in their order}"""
        names = {s['id']: s['name'] for s in q('select id,name from series')}
        items = q('select series_id s,book_id b,child_series_id c,series_number n,sort_order o from series_items order by id').fetchall()
        parents = {}
        for i in items:
            if i['c']:
                parents.setdefault(i['c'], []).append(i['s'])

        def above(s, seen):
            for p in parents.get(s, []):
                if p not in seen:
                    seen.append(p)
                    above(p, seen)
            return seen
        for i in items:
            if i['b'] in books and i['s'] in names:
                books[i['b']]['series'].append(dict(id=i['s'], name=names[i['s']], num=i['n'], above=[names[p] for p in above(i['s'], [i['s']])[1:] if p in names]))
        tree = {s: dict(name=n, parents=[], books=[], kids=[]) for s, n in names.items()}
        for i in sorted(items, key=lambda i: (*rank(i['o']), *rank(i['n']))):
            if i['s'] not in tree:
                continue
            if i['b'] in books and all(b != i['b'] for b, _ in tree[i['s']]['books']):
                tree[i['s']]['books'].append((i['b'], i['n']))
            # a series that is above and below another at once is an error of the catalog; then the link counts for nothing
            if i['c'] in tree and i['c'] not in tree[i['s']]['kids'] and i['c'] not in above(i['s'], [i['s']]):
                tree[i['s']]['kids'].append(i['c'])
                tree[i['c']]['parents'].append(i['s'])
        return tree

    def _genres(self, q, books):
        rows = {g['id']: (g['parent_id'], g['name']) for g in q('select id,parent_id,name from genres')}
        self.genre_names = {i: n for i, (_, n) in rows.items()}
        self.genre_parent = {}
        for i in rows:
            top, seen = i, {i}
            while rows.get(top, (None,))[0] in rows and rows[top][0] not in seen:
                top = rows[top][0]
                seen.add(top)
            self.genre_parent[i] = top
        for r in q('select book_id b,genre_id g from book_genres order by id'):
            if r['b'] in books and r['g'] in rows:
                top = self.genre_parent[r['g']]
                link = (top, r['g'] if top != r['g'] else 0)
                if link not in books[r['b']]['links']:
                    books[r['b']]['links'].append(link)
        for b in books.values():
            b['adult'] = b['adult'] or any('18+' in (self.genre_names.get(g) or '') for link in b['links'] for g in link)
            with_sub = {g for g, s in b['links'] if s}
            b['links'] = [x for x in b['links'] if x[1] or x[0] not in with_sub] or [(0, 0)]
        self.subs = {}
        for e in self.editions.values():
            for g, s in e['book']['links']:
                self.subs.setdefault(g, set())
                if s:
                    self.subs[g].add(s)

    # ---------- texts ----------
    def genres_of(self, e, tr):
        names = tr.get('genres', {})
        out = []
        for g, s in e['book']['links']:
            for i in (g, s):
                if i and (n := names.get(self.genre_names[i], self.genre_names[i])) not in out:
                    out.append(n)
        return out

    def rating(self, e):
        """Community rating: the sites together, each weighs as much as it has votes. (rating, votes) or None"""
        r = list(e['book']['ratings'].values())
        weight = sum(max(v, 1) for _, v in r)
        return (sum(x * max(v, 1) for x, v in r) / weight, sum(v for _, v in r)) if r else None

    def metadata(self, e, tr, files=None, ratings=True, own=None, hidden=()):
        """metadata.json in the format Audiobookshelf reads. own: average and votes on this server, of the book and of the recording; hidden: tags of stop lists."""
        b = e['book']
        series, have = [], set()
        for s in b['series']:
            if s['name'] not in have:
                series.append(s['name'] + (f" #{num(s['num'])}" if s['num'] is not None else ''))
                have.add(s['name'])
        for s in b['series']:  # upper levels go without a number, otherwise nesting is lost
            for n in s['above']:
                if n not in have:
                    series.append(n)
                    have.add(n)
        text, tags = [], list(e['labels']) + list(hidden)
        rated = self.rating(e) if ratings else None
        if rated:
            value, votes = rated
            text.append(MARK + tr['rating'].format(rating=f'{value:.1f}'.replace('.', tr['decimal']), votes=votes))
            tags.append(tr['rating_tag'].format(n=int(value)))
        for mark, words in zip(own or (), (tr['own_rating'], tr['own_voice'])):
            if mark:
                text.append(MARK + words.format(rating=f'{mark[0]:.1f}'.replace('.', tr['decimal']), votes=mark[1]))
        own = own and own[0]
        if own:
            if not rated:
                tags.append(tr['rating_tag'].format(n=int(own[0])))
        if e['translators']:
            text.append(tr['translators'].format(names=', '.join(e['translators'])))
        if b['description']:
            text.append(b['description'])
        chapters, at = [], 0.0
        for k, f in enumerate(files or []):
            n = float(f['sec'] or 0)
            chapters.append(dict(id=k, start=at, end=at + n, title=f['title'] or tr['part'].format(n=k + 1)))
            at += n
        sub = (b['subtitle'] or '').split(';')[0].strip()
        return dict(tags=tags, chapters=chapters if files and all(f['sec'] for f in files) else [], title=b['title'],
                    subtitle=sub if sub and sub != b['title'] else '', authors=[self.people[a] for a in b['authors']], narrators=e['readers'],
                    series=series, genres=self.genres_of(e, tr), publishedYear=str(b['year']) if b['year'] else None,
                    publisher=e['publisher'], description='\n'.join(text), isbn=None, asin=None,
                    language=tr.get('langs', {}).get(e['code'], e['lang']), explicit=b['adult'], abridged=False)

    def fingerprint(self, e):
        return hashlib.sha1(repr((e, [self.people[a] for a in e['book']['authors']], [self.genre_names.get(i) for x in e['book']['links'] for i in x])).encode()).hexdigest()

    # ---------- choice ----------
    def everything(self):
        return self.remember(dict(genres=sorted(self.subs), subs=sorted({s for x in self.subs.values() for s in x} | {0}),
                                  langs=sorted({e['code'] for e in self.editions.values()}), authors_off=[], books_off=[]))

    def remember(self, sel):
        """The choice plus the subgenres that existed when it was made."""
        return dict(sel, seen={str(g): sorted(s) for g, s in self.subs.items()})

    def expand(self, sel):
        """The choice in terms of this catalog: a genre taken whole includes its later subgenres."""
        subs = set(sel['subs'])
        for g, now in self.subs.items():
            seen = set(sel.get('seen', {}).get(str(g), []))
            if g in sel['genres'] and seen <= subs:
                subs |= now - seen
        return dict(sel, subs=sorted(subs))

    def wanted(self, sel):
        sel = self.expand(sel)
        genres, subs, langs = set(sel['genres']), set(sel['subs']), set(sel['langs'])
        a_off, b_off = set(sel['authors_off']), set(sel['books_off'])
        out = []
        for i, e in self.editions.items():
            b = e['book']
            if e['code'] in langs and b['id'] not in b_off and any(g in genres and s in subs for g, s in b['links']) \
                    and (not b['authors'] or any(a not in a_off for a in b['authors'])):
                out.append(i)
        return out

    def size(self, e):
        if e['kind'] == 'text':
            return e['text']['size'] or 0
        return sum(f['size'] or 0 for f in e['files']) or int((e['seconds'] or 0) * (e['kbps'] or 64) * 125)

    def for_page(self, tr, shown=lambda i: True):
        names, langs = tr.get('genres', {}), {}
        books = {}
        for i, e in self.editions.items():
            if not shown(i):
                continue
            b = books.setdefault(e['book']['id'], [e['book']['id'], e['book']['title'], e['book']['authors'], e['book']['links'], {}])
            v = b[4].setdefault(e['code'], [0, 0])
            v[0] += e['kind'] == 'audio'
            v[1] += round(self.size(e) / 1e6)
            langs[e['code']] = tr.get('langs', {}).get(e['code'], e['lang']) or e['code']
        used = {i for b in books.values() for x in b[3] for i in x if i}
        return dict(books=list(books.values()), genres={i: names.get(self.genre_names[i], self.genre_names[i]) for i in used},
                    authors=self.people, langs=langs)
