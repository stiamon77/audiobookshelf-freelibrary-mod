"""«Want to listen»: an ordinary playlist of the listener. Its books are downloaded at night, the phone tells about them in the morning.

The playlist belongs to Audiobookshelf and only its owner can read it, so the module keeps a copy of what is in it and looks again
whenever the owner is here. A phone asks for the news with a key of its own, which opens nothing else."""
import logging
import secrets
import threading
import time
import urllib.error

log = logging.getLogger('freelib')
WISH_TABLES = '''
  create table if not exists wishes (user text primary key, playlist text, key text, looked integer not null default 0);
  create table if not exists wish_items (user text not null, item integer not null, place integer not null, at integer not null,
    night integer not null default 0, told integer not null default 0, primary key (user, item));
'''  # night: when it was sent for; told: the phone has said that it is here
LOOK = 120  # seconds between looks at the playlist while its owner is here
LATE = 4 * 3600  # a server that was off at the hour begins later, but not in the daytime


class Wishes:
    """Part of Module."""
    wish_locks = {}  # {user: lock}: a slow answer for one does not keep the others waiting
    wish_looking = set()
    wish_ran = None

    # ---------- the playlist ----------
    def wish_names(self):
        return {t['wish_list'] for t in self.locales.values()}

    def wish_lock(self, me):
        return self.wish_locks.setdefault(me['id'], threading.RLock())

    def wish_row(self, user):
        return next(iter(self.st.q('select * from wishes where user=?', user)), None)

    def wish_find(self, me, token):
        """The playlist, or None. Known by its number, so that it may be renamed; a new one, by its name."""
        row = self.wish_row(me['id'])
        rows = self.abs.call('GET', f"/api/libraries/{self.st.get('library_id')}/playlists", token)['results']
        found = next((p for p in rows if row and p['id'] == row['playlist']), None) or next((p for p in rows if p['name'] in self.wish_names()), None)
        self.st.q('insert into wishes (user,playlist,key,looked) values (?,?,?,?) on conflict(user) do update set playlist=excluded.playlist,looked=excluded.looked',
                  me['id'], found and found['id'], secrets.token_hex(24), int(time.time()))
        return found

    def wish_look(self, me, token):
        """Look what is in the playlist now and put it down. What has been heard since it was put there leaves it."""
        with self.wish_lock(me):
            found = self.wish_find(me, token)
            ids = [x['libraryItemId'] for x in (found or {}).get('items', [])]
            known = {abs_id: i for i, abs_id, _ in self.known(me, ids)}
            old, now = {r['item']: r for r in self.st.q('select * from wish_items where user=?', me['id'])}, int(time.time())
            heard = {}  # {book: when it was finished}, whoever read it
            finished = {abs_id: last for abs_id, (done, _, last) in (me.get('marks') or {}).items() if done} if known else {}
            for i, abs_id, _ in self.known(me, finished):
                b = self.whole.editions[i]['book']['id']
                heard[b] = max(heard.get(b, 0), finished[abs_id] / 1000)
            gone = [a for a, i in known.items() if i in old and heard.get(self.whole.editions[i]['book']['id'], 0) > old[i]['at']]
            if gone:
                self.abs.call('POST', f"/api/playlists/{found['id']}/batch/remove", token, {'items': [{'libraryItemId': a} for a in gone]})
            left = [known[a] for a in ids if a in known and a not in gone]
            for i in set(old) - set(left):
                self.st.q('delete from wish_items where user=? and item=?', me['id'], i)
            for n, i in enumerate(left):
                self.st.q('insert into wish_items (user,item,place,at) values (?,?,?,?) on conflict(user,item) do update set place=excluded.place', me['id'], i, n, now)
            return found and dict(found, items=[x for x in found['items'] if x['libraryItemId'] not in gone])

    def wish_tend(self, me, token):
        """The owner is here: look at his playlist now and then, without making him wait."""
        row = self.wish_row(me['id'])
        if me['type'] == 'guest' or not self.cat or not self.st.get('library_id') or row and time.time() - row['looked'] < LOOK or me['id'] in self.wish_looking:
            return
        self.wish_looking.add(me['id'])

        def look():
            try:
                self.wish_look(me, token)
            except (OSError, urllib.error.HTTPError, self.Fail) as x:
                log.warning('the playlist of wishes: %s', x)
                self.st.q('update wishes set looked=? where user=?', int(time.time()), me['id'])
            finally:
                self.wish_looking.discard(me['id'])
        threading.Thread(target=look, daemon=True, name='wishes').start()

    def wished(self, me):
        """{recordings of the list}"""
        return {r['item'] for r in self.st.q('select item from wish_items where user=?', me['id'])}

    def wish(self, me, x, token):
        """Put books on the list or take them off."""
        known = {a for _, a, _ in self.known(me, x['items'])}
        items = [a for a in x['items'] if a in known]  # in the order they were named
        if not items:
            raise self.Fail('not_found')
        with self.wish_lock(me):  # pressed on two devices at once, there is still one playlist
            found, body = self.wish_look(me, token), {'items': [{'libraryItemId': a} for a in items]}
            if x.get('on', True):
                if found:
                    self.abs.call('POST', f"/api/playlists/{found['id']}/batch/add", token, body)
                else:
                    name = self.tr(x.get('lang'))['wish_list']
                    self.abs.call('POST', '/api/playlists', token, dict(body, name=name, libraryId=self.st.get('library_id')))
            elif found:
                self.abs.call('POST', f"/api/playlists/{found['id']}/batch/remove", token, body)
            self.wish_look(me, token)
            return self.wish_view(me)

    # ---------- what is shown ----------
    def wish_next(self):
        """When the next night begins: seconds since 1970, or None when nothing is downloaded at night"""
        dl = self.st.get('download')
        if not dl['night']:
            return None
        now = time.localtime()
        at = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, dl['night_hour'], 0, 0, 0, 0, -1))
        return int(at if at > time.time() else time.mktime((now.tm_year, now.tm_mon, now.tm_mday + 1, dl['night_hour'], 0, 0, 0, 0, -1)))

    def wish_view(self, me):
        """The list with the state of each book; key: for the news on the phone."""
        row, waiting, out = self.wish_row(me['id']) or {}, set(self.waiting()), {}
        for r in self.st.q('select w.item i,c.abs_id a,c.state s,x.error e from wish_items w join cards c on c.id=w.item left join items x on x.id=w.item where w.user=? order by w.place', me['id']):
            if (e := self.whole.editions.get(r['i'])) and r['a']:
                now = self.loading.get(r['i'])
                state = r['s'] if r['s'] != 'stub' else 'loading' if now else 'queued' if r['i'] in waiting else 'stub'
                out[r['a']] = dict(state=state, size=round(self.whole.size(e)), percent=min(99, int(100 * now['done'] / now['total'])) if now and now['total'] else None,
                                   error=r['e'] if state == 'stub' and (r['e'] != 'low_space' or self.low_space) else None)
        left = [x for x in out.values() if x['state'] == 'stub']
        return dict(playlist=row.get('playlist'), key=row.get('key'), next=self.wish_next(), items=out, left=len(left), size=sum(x['size'] for x in left), can_download=self.may_download(me))

    def wish_page(self, me, token):
        if me['type'] == 'guest' or not self.cat or not self.st.get('library_id'):
            raise self.Fail('not_found')
        self.wish_look(me, token)
        return self.wish_view(me)

    # ---------- at night ----------
    def wish_night(self):
        """At the hour all the lists are sent for, the first books of everybody first. What there is no room for waits for the next night."""
        dl, now = self.st.get('download'), time.localtime()
        begin = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, dl['night_hour'], 0, 0, 0, 0, -1))
        day = time.strftime('%Y-%m-%d ', now) + str(dl['night_hour'])  # another hour chosen today counts as another night
        if not dl['night'] or not 0 <= time.time() - begin < LATE or self.wish_ran == day or self.st.get('wish_ran') == day:
            return
        self.wish_ran = self.st.set('wish_ran', day)
        rows = self.st.q("select w.user,w.item from wish_items w join items i on i.id=w.item where i.state='stub' and i.gone=0 and i.abs_id is not null order by w.place,w.at,w.user")
        at, sent = int(time.time()), 0
        for r in rows:
            if not (self.cat.editions.get(r['item']) or {}).get('magnets'):
                continue
            self.st.q("update items set asked=?,asked_by=?,night=1,error=null,again_at=null where id=? and state='stub' and asked is null", at + sent, r['user'], r['item'])
            self.st.q('update wish_items set night=?,told=0 where user=? and item=?', at, r['user'], r['item'])
            sent += 1
        if sent:
            log.info('night: %d books from the lists of wishes', sent)
            self.wake.set()

    def wish_news(self, key, x):
        """For the phone: what has come at night and has not been told yet, and how many books are still on the way. told: what it has shown."""
        row = next(iter(self.st.q('select user from wishes where key=?', key)), None) if len(key) >= 32 else None
        if not row:
            return None
        for a in x.get('told') or []:
            self.st.q('update wish_items set told=1 where user=? and item in (select id from cards where abs_id=?)', row['user'], str(a))
        out = []
        for r in self.st.q("select c.abs_id a,w.item i from wish_items w join cards c on c.id=w.item where w.user=? and w.night>0 and w.told=0 and c.state='audio' order by w.place", row['user']):
            if e := self.whole.editions.get(r['i']):
                out.append(dict(id=r['a'], title=e['book']['title'], author=', '.join(self.whole.people[a] for a in e['book']['authors'][:2]), seconds=e['seconds']))
        waiting = set(self.waiting())
        coming = sum(r['item'] in waiting for r in self.st.q('select item from wish_items where user=? and night>?', row['user'], int(time.time()) - 86400))
        return dict(playlist=self.wish_row(row['user'])['playlist'], books=out, coming=coming)
