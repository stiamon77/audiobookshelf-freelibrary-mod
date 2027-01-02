"""Choosing books on the shelf by several conditions at once: length, narrator, genre, is there a text, is it on the server, what one has heard already, the rating.
Audiobookshelf has one condition at a time. Conditions of one kind widen the choice, different kinds narrow it; they have to hold for the same recording.

For every value the page shows how many books it would leave, so that nobody gets an empty shelf."""
import json
import time
import unicodedata
import urllib.parse

LENGTHS = {'1': (0, 1), '5': (1, 5), '10': (5, 10), '20': (10, 20), 'more': (20, 1e9)}  # hours
HAS = ('sound', 'text', 'here')
MINE = ('new', 'begun', 'done')
RATINGS = (9, 8, 7)
MANY = 50  # chosen narrators or genres
KEEP = 60  # seconds the list of what this person may see is used again while he tries conditions


def plain(text):
    return unicodedata.normalize('NFKC', str(text or '')).casefold().replace('ё', 'е')


def read(text):
    """What came with the address -> {kind: set of values}; None: nothing is chosen. What is not known is left out: the page may be newer."""
    try:
        x = json.loads(text or '{}')
    except ValueError:
        return None
    if not isinstance(x, dict):
        return None
    get = lambda k: x[k] if isinstance(x.get(k), list) else []  # noqa: E731
    out = dict(len={v for v in map(str, get('len')) if v in LENGTHS}, has={v for v in HAS if v in get('has')}, mine={v for v in MINE if v in get('mine')},
               voice={v for v in get('voice')[:MANY] if type(v) is int}, genre={v for v in get('genre')[:MANY] if type(v) is int},
               rating={x['rating']} if x.get('rating') in RATINGS else set())
    return out if any(out.values()) else None


class Pick:
    """Part of Module"""
    pick_kept = (None, None)

    def pick_facts(self):
        """{recording: (has a sound, has a text, narrators, genres, rating)}: what does not change until the catalog does"""
        x = self.st.get('extras')
        rated = bool(x['ratings'] and x['community'])
        key = (self.whole, rated, self.addons_text())
        if self.pick_kept[0] != key:
            out, books = {}, {}
            for i, e in self.whole.editions.items():
                b = e['book']
                if b['id'] not in books:
                    r = self.whole.rating(e) if rated else None
                    books[b['id']] = frozenset(g for link in b['links'] for g in link if g), r and r[0]
                out[i] = (e.get('kind') != 'text', bool(e.get('text') and self.text_of(i) or e.get('own_text')), frozenset(e['reader_ids']), *books[b['id']])
            self.pick_kept = key, out
        return self.pick_kept[1]

    def pick_test(self, me, pick):
        """function(recording, its seconds) -> (kinds of conditions it does not meet, {kind: values it has}); None: not a book of ours"""
        facts, E, pick = self.pick_facts(), self.whole.editions, pick or {}
        state = {r['id']: r['state'] for r in self.st.q('select id,state from cards where abs_id is not null')}
        texts = {r['item'] for r in self.st.q("select item from texts where state='here'")}
        ids, heard = {r['abs_id']: r['id'] for r in self.st.q('select id,abs_id from cards where abs_id is not null')}, {}
        for abs_id, (done, part, _) in me['marks'].items():  # a book is heard whichever recording it was
            if (e := E.get(ids.get(abs_id))) and (done or part > 0):
                heard[e['book']['id']] = 'done' if done or heard.get(e['book']['id']) == 'done' else 'begun'
        want_has = pick.get('has', set())
        rest = [k for k in ('len', 'voice', 'genre', 'mine') if pick.get(k)]
        least = min(pick['rating']) if pick.get('rating') else None

        def test(i, seconds):
            f = facts.get(i)
            if not f:
                return None
            sound, text, voices, genres, rating = f
            now = state.get(i)
            sound = sound and not (now == 'own' and not seconds)
            has = dict(sound=sound, text=text, here=sound and now in ('audio', 'own') or i in texts or now == 'own')
            length = next((k for k, (a, b) in LENGTHS.items() if a * 3600 <= seconds < b * 3600), None) if sound and seconds and seconds > 1 else None
            values = dict(len=(length,) if length else (), voice=voices, genre=genres, mine=(heard.get(E[i]['book']['id'], 'new'),))
            fails = {k for k in rest if not pick[k].intersection(values[k])} | {h for h in want_has if not has[h]}
            if least and not (rating and round(rating, 1) >= least):
                fails.add('rating')
            return fails, values, has, rating
        return test

    def pick_out(self, me, pick, rows, ids):
        """The rows of a shelf that meet the conditions"""
        test = self.pick_test(me, pick)
        return [r for r in rows if (i := ids.get(r['id'])) is not None and (x := test(i, r['media'].get('duration') or 0)) and not x[0]]

    def pick_page(self, me, x, token):
        """How many books there are for every condition, with the other ones as they are chosen. path: the shelf; find: what is typed to look for a narrator or a genre."""
        url, lib = urllib.parse.urlsplit(x['path']), self.st.get('library_id')
        q = dict(urllib.parse.parse_qsl(url.query))
        if not lib or url.path != f'/api/libraries/{lib}/items' or not self.cat or me['type'] == 'guest':
            raise self.Fail('not_found')
        pick, one, tr = read(q.get('pick')) or {}, self.st.get('one_card'), self.tr(x.get('lang'))
        E, hidden = self.whole.editions, self.hidden_for(me)
        ids = {r['abs_id']: r['id'] for r in self.st.q('select id,abs_id from cards where abs_id is not null')}
        test = self.pick_test(me, pick)
        found, count = set(), dict(len={}, has={}, mine={}, voice={}, genre={}, rating={})

        def add(kind, value, unit):
            count[kind].setdefault(value, set()).add(unit)
        for abs_id, seconds in self.pick_rows(me, lib, q.get('filter'), token):
            i = ids.get(abs_id)
            t = i is not None and i not in hidden and test(i, seconds)
            if not t:
                continue
            fails, values, has, rating = t
            if len(fails) > 1:
                continue
            unit, only = E[i]['book']['id'] if one else i, next(iter(fails), None)
            if not fails:
                found.add(unit)
            for k in ('len', 'mine', 'voice', 'genre') if not fails else (only,) if only in values else ():
                for v in values[k]:
                    add(k, v, unit)
            for h in HAS:
                if has[h] and (not fails or only == h):
                    add('has', h, unit)
            if rating and only in (None, 'rating'):
                for least in RATINGS:
                    if round(rating, 1) >= least:
                        add('rating', least, unit)
        n = {k: {v: len(s) for v, s in c.items()} for k, c in count.items()}
        names, find = tr.get('genres', {}), x.get('find') if isinstance(x.get('find'), dict) else {}

        def genre(g):
            if g not in self.whole.genre_names:
                return None
            name, top = names.get(self.whole.genre_names[g], self.whole.genre_names[g]), self.whole.genre_parent.get(g, g)
            return name if top == g or top not in self.whole.genre_names else f'{names.get(self.whole.genre_names[top], self.whole.genre_names[top])}: {name}'

        def listed(kind, name, most):
            """The chosen ones first, then those with more books; when something is typed, only what fits it"""
            word, chosen = plain(find.get(kind)).split(), pick.get(kind, set())
            rows = sorted((-c, name(v) or '', v) for v, c in n[kind].items() if name(v) and v not in chosen
                          and (all(w in plain(name(v)) for w in word) if word else kind != 'genre' or self.whole.genre_parent.get(v, v) == v))
            return [dict(id=v, name=name(v), n=n[kind].get(v, 0), on=True) for v in sorted(chosen, key=lambda v: name(v) or '') if name(v)] + [dict(id=v, name=s, n=-c) for c, s, v in rows[:most * 3 if word else most]]
        return dict(total=len(found), len={k: n['len'].get(k, 0) for k in LENGTHS}, has={k: n['has'].get(k, 0) for k in HAS}, mine={k: n['mine'].get(k, 0) for k in MINE},
                    rating={str(k): n['rating'].get(k, 0) for k in RATINGS} if any(f[4] for f in self.pick_facts().values()) else None,
                    voice=listed('voice', self.whole.readers.get, 6), genre=listed('genre', genre, 10))

    def pick_rows(self, me, lib, stock, token):
        """[(item, seconds)] this person may see, with the stock filter of Audiobookshelf"""
        key = (me['id'], f'pick {stock}')
        found = self.shelves.get(key)
        if not found or found[0] < time.time():
            got = self.kept(me, f'/api/libraries/{lib}/items?' + urllib.parse.urlencode(sorted({'limit': 0, 'minified': 1, **({'filter': stock} if stock else {})}.items())), token)
            found = self.shelves[key] = time.time() + KEEP, [(r['id'], r['media'].get('duration') or 0) for r in got['results']]
        return found[1]
