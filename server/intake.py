"""How a catalog comes to this server: by a link, by the permanent link, from a file. It may be tens of gigabytes, so it is downloaded by
itself, while the rest of the module goes on working; after a break, a pause or a restart it goes on from the same place.

A catalog is one file (.sqlite, .sqlite.gz, .tar with covers) or a folder of parts with a manifest.json: the database and packs of covers,
a thousand in each. The name of a part says what is in it, so of a new version only the parts that have changed are downloaded.
Archives lie in the folder for books, see home.py. With the data of the module are only the small files:
  incoming/made, incoming/ready   the unpacked database and the index of covers, before they are taken into use
  base                            what is in use
"""
import concurrent.futures
import gzip
import hashlib
import http.client
import json
import logging
import os
import re
import shutil
import sqlite3
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque

import forever
from catalog import BadCatalog, Catalog
from covers import read_index, sha

log = logging.getLogger('freelib')
PART = re.compile(r'[A-Za-z0-9][\w.-]{0,150}')
SPARE = 1 << 30  # bytes that stay free on the disk with the books
SPARE_HERE = 200 << 20  # and on the one with the data of the module, where only the database is unpacked
# The source may be back: the download waits and tries again. Everything else is for a person to put right.
AGAIN = {'link_failed', 'link_no_peers', 'link_no_dht', 'link_no_record', 'link_busy'}
WAITS = [int(x) for x in (os.environ.get('FL_BASE_WAITS') or '15 60 300 900 1800 3600').split()]
QUICK = WAITS[0] / 15  # seconds to the first attempt after a short break
TOGETHER = 3  # parts from a site at a time


class Stopped(Exception):
    pass


class Intake:
    """Part of the module, see freelib.py"""
    base = base_run = base_thread = None
    base_lock = threading.RLock()

    # ---------- what is going on ----------
    def base_view(self):
        """For the page: how far it is, how fast, how long it will take."""
        b = self.base
        if not b:
            return None
        now = time.time()
        line = [x for x in list(b['line']) if x[0] > now - 20]
        speed = max(0, line[-1][1] - line[0][1]) / max(1, now - line[0][0]) if len(line) > 1 else 0
        out = {k: b[k] for k in ('state', 'stage', 'done', 'total', 'peers', 'parts', 'reused', 'error', 'params', 'at', 'url', 'kind', 'first')}
        going = b['state'] == 'run'
        return dict(out, speed=round(speed) if going else 0, eta=round((b['total'] - b['done']) / speed) if going and b['stage'] in ('get', 'upload') and speed > 1000 and b['total'] and now - line[0][0] > 3 else None,
                    seconds=round(b['spent'] + (now - b['since'] if going else 0)), got=b['got'])

    def base_say(self, stage, done=0, total=0, **x):
        b = self.base
        if b['stage'] != stage:
            b.update(line=deque(maxlen=400), peers=None, parts=None, **(dict(kept=(b['done'], b['total'])) if b['stage'] == 'get' else {}))
        gain = done - b['done'] if stage in ('get', 'upload') and b['stage'] == stage else 0
        if gain > 0:
            b['moved'] = time.time()
        if stage in ('get', 'upload') and (not b['line'] or time.time() - b['line'][-1][0] > .5):
            b['line'].append((time.time(), done))
        if stage in ('get', 'upload'):
            b['got'] = max(b['got'], done)  # going on after a break starts at zero again
        b.update(x, stage=stage, done=done, total=total)

    def base_stop(self, run):
        """Called in every loop: the module stops, or somebody pressed Stop, or another link was given."""
        if self.stopping or self.base_run is not run:
            raise Stopped

    def base_known_bad(self, etag):
        """This version has come once and cannot be used: by the clock it is not downloaded again and again, tens of gigabytes each time."""
        self.base['version'] = etag
        return not self.base['by_hand'] and self.st.get('bad_base') == etag

    def base_busy(self):
        return bool(self.base and self.base['state'] == 'run')

    def base_start(self, url, apply=None, kind='url', by_hand=True):
        """Load the catalog. The same one that is being loaded already goes on."""
        with self.base_lock:
            b = self.base
            if b and b['state'] in ('run', 'wait') and b['url'] == url and kind == b['kind']:
                if b['state'] == 'wait' and by_hand:
                    self.base_wake.set()
                return
            run = self.base_run = object()
            self.base_wake = threading.Event()
            self.base = dict(state='run', stage='find', done=0, total=0, peers=None, parts=None, reused=0, got=0, error=None, params={}, at=None, url=url, kind=kind, first=not self.cat, by_hand=by_hand,
                             line=deque(maxlen=400), since=time.time(), spent=0, moved=0, kept=(0, 0))
            self.st.set('want', dict(url=url, apply=apply, kind=kind))
            self.base_thread = threading.Thread(target=self.base_loop, args=(run, url, apply, kind, by_hand, self.base_thread), daemon=True, name='base')
            self.base_thread.start()

    def base_pause(self):
        """Stop, but keep what has come."""
        with self.base_lock:
            if self.base and self.base['state'] in ('run', 'wait'):
                self.base_run = None
                self.base_wake.set()
                self.base.update(state='paused', error=None, at=None, spent=self.base['spent'] + (time.time() - self.base['since'] if self.base['state'] == 'run' else 0))
                self.st.set('want', dict(self.st.get('want') or {}, paused=True, done=self.base['done'], total=self.base['total']))

    def base_go_on(self):
        want = self.st.get('want')
        if want and (not self.base or self.base['state'] != 'run'):
            if self.base and self.base['state'] == 'wait':
                return self.base_wake.set()
            self.base = None
            self.base_start(want['url'], want.get('apply'), want['kind'])

    def base_forget(self):
        """Stop and delete what has come."""
        with self.base_lock:
            self.base_run = self.base = None
            self.st.set('want', None)
        self.home_clear('get', 'up', 'made')
        shutil.rmtree(self.file('incoming/made'), ignore_errors=True)

    def base_resume(self):
        """After a restart of the module"""
        for n in ('incoming.raw', 'incoming.raw.db', 'incoming.sqlite'):  # of earlier versions
            if os.path.exists(self.file(n)):
                os.remove(self.file(n))
        for n in ('incoming.base', 'incoming.covers', 'incoming/made'):
            shutil.rmtree(self.file(n), ignore_errors=True)
        self.home_clear('made')
        ready = self.file('incoming/ready')
        try:  # a version that waited to be confirmed
            if self.cat and os.path.exists(ready + '/catalog.sqlite'):
                cat = Catalog(ready + '/catalog.sqlite')
                with open(ready + '/about.json', encoding='utf-8') as f:
                    self.pending = dict(cat=cat, etag=json.load(f).get('etag'), version=cat.meta['version'], **self.diff(cat))
        except (BadCatalog, OSError, ValueError) as x:
            log.warning('the version that waited: %s', x)
            shutil.rmtree(ready, ignore_errors=True)
            self.home_clear('ready')
        want = self.st.get('want')
        if want and want.get('paused'):
            self.base_wake = threading.Event()
            self.base = dict(state='paused', stage='get', done=want.get('done', 0), total=want.get('total', 0), peers=None, parts=None, reused=0, got=0, error=None, params={}, at=None, url=want['url'],
                             kind=want['kind'], first=not self.cat, line=deque(), since=time.time(), spent=0, moved=0, kept=(want.get('done', 0), want.get('total', 0)))
        elif want:
            self.base_start(want['url'], want.get('apply'), want['kind'], by_hand=False)

    def base_loop(self, run, url, apply, kind, by_hand, before):
        tries = 0
        if before:  # it works in the same folder, and is about to stop
            before.join(60)
        while True:
            self.base['moved'] = 0
            if self.home_thread and self.home_thread is not threading.current_thread():  # everything is moving to another disk
                self.home_thread.join()
            try:
                if not self.home_here():
                    raise self.Fail('folder_not_writable')
                if kind == 'url':
                    got = self.base_forever(run, url) if forever.parse(url) else self.base_site(run, url)
                else:
                    got = self.base_file(run, url)
                if got:
                    self.base_open(run, got, url, kind, apply)
                    b = self.base
                    self.st.set('last_base', dict(seconds=round(b['spent'] + time.time() - b['since']), got=b['got'], reused=b['reused'], at=int(time.time())))
                with self.base_lock:
                    if self.base_run is run:
                        self.base = self.base_run = None
                        self.st.set('want', None)
                return
            except Stopped:
                return
            except self.Fail as x:
                code, params = x.code, x.params
                if code not in AGAIN:
                    log.warning('the catalog: %s %s', code, params or '')
            except Exception:
                log.exception('the catalog')
                code, params = 'internal', {}
            with self.base_lock:
                if self.base_run is not run:
                    return
                b = self.base
                b.update(spent=b['spent'] + time.time() - b['since'], error=code, params=params)
                self.st.merge('source', error=code, checked=int(time.time()))
                begun = self.base_begun()
                if b['stage'] != 'get':  # it has asked once more, and nobody has answered: how far it was is still true
                    b.update(stage='get', done=b['kept'][0], total=b['kept'][1])
                if code not in AGAIN or not (begun or b['first']):  # a check by the clock will be repeated by the clock
                    b.update(state='failed')
                    self.st.set('want', None)
                    if code not in AGAIN and not code.startswith('base_no_space'):
                        self.st.set('bad_base', b.get('version'))
                    if not by_hand:
                        self.base = None
                    if not begun:
                        self.home_clear('get')
                    return
                tries = 0 if b['moved'] else tries + 1
                pause = WAITS[min(tries, len(WAITS) - 1)]
                b.update(state='wait', at=int(time.time() + pause), speed=0)
                log.info('the catalog: %s, %d of %d; again in %d s', code, b['done'], b['total'], pause)
            self.base_wake.wait(pause)
            self.base_wake.clear()
            if self.base_run is not run or self.stopping:
                return
            self.base.update(state='run', error=None, at=None, since=time.time(), line=deque(maxlen=400))

    def base_begun(self):
        """Is there something to go on from?"""
        return any(n != 'manifest.json' and not n.endswith(('.note', '.torrent')) and os.stat(os.path.join(a, n)).st_blocks for a, _, nn in os.walk(self.big('get')) for n in nn)

    def base_room(self, need):
        """Is there a place for so many bytes more?"""
        os.makedirs(self.home(), exist_ok=True)
        free = shutil.disk_usage(self.home()).free
        if free < need + SPARE:
            raise self.Fail('base_no_space', need=round((need + SPARE) / 1e9, 1), free=round(free / 1e9, 1))

    def base_room_here(self, need):
        """The same for the disk of the module itself"""
        free = shutil.disk_usage(self.cfg.data).free
        if free < need + SPARE_HERE:
            raise self.Fail('base_no_space_here', need=round((need + SPARE_HERE) / 1e9, 1), free=round(free / 1e9, 1))

    def base_whole(self):
        """Is everything here that the catalog in use came with? The folder may have been deleted by hand."""
        try:
            with open(self.file('base/about.json'), encoding='utf-8') as f:
                return all(os.path.exists(os.path.join(self.big('files'), n)) for n in json.load(f)['files'])
        except (OSError, ValueError, KeyError):
            return True  # without covers, or of an earlier version

    def base_have(self):
        """{name: path} of the packs that are on this server already"""
        out = {}
        for d in (self.big('ready'), self.big('files')):
            if os.path.isdir(d):
                out.update({n: os.path.join(d, n) for n in os.listdir(d)})
        return out

    def base_same(self, have, name, size):
        return name in have and name.startswith('covers_') and os.path.getsize(have[name]) == size

    def base_get(self, source):
        """The folder for the download. Of another source or version: emptied."""
        d, note = self.big('get'), self.big('get.json')
        try:
            same = json.load(open(note, encoding='utf-8')) == source
        except (OSError, ValueError):
            same = False
        if not same:
            shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d, exist_ok=True)
        with open(note, 'w', encoding='utf-8') as f:
            json.dump(source, f)
        return d

    # ---------- the permanent link ----------
    def base_forever(self, run, url):
        """The DHT says which torrent is the newest catalog, the torrent brings it, the key in the link proves that it is the right one."""
        key, salt = forever.parse(url)
        src, x = self.st.get('source'), self.p2p_settings()
        if not self.p2p:
            raise self.Fail('link_no_p2p')
        if x['proxy_host']:
            raise self.Fail('link_proxy')
        self.base_say('find')
        try:
            with forever.Net(self.cfg.dht, x['interface'], self.file('dht.json')) as net:
                r = net.get(key, salt)
        except forever.NoRecord as e:
            raise self.Fail('link_no_record' if e.answered else 'link_no_dht') from e
        except OSError as e:
            raise self.Fail('link_no_dht') from e
        self.base_stop(run)
        h, same = r['v'][b'ih'].hex().upper(), src['url'] == url
        if same and self.cat and self.base_whole() and (src['etag'] == h or r['seq'] < src['seq'] or self.pending and self.pending['etag'] == h):
            self.st.merge('source', checked=int(time.time()), error=None)
            return None
        if self.base_known_bad(h):
            self.st.merge('source', checked=int(time.time()))
            return None
        got = dict(key=key, etag=h, seq=r['seq'])
        if mine := self.p2p.offered.get(h):  # made on this very server
            return dict(got, files=self.base_bring(run, {'catalog': mine} if os.path.isfile(mine) else self.base_folder(os.path.join(mine, 'manifest.json'))))
        d, have = self.base_get(dict(hash=h)), self.base_have()

        def room(total, reused):
            self.base['reused'] = reused
            self.base_room(max(0, total - sum(os.stat(os.path.join(a, n)).st_blocks * 512 for a, _, nn in os.walk(d) for n in nn)) + total // 20)

        def tell(done, speed, peers, total, checking):
            if checking is None:
                self.base_say('get', done, total, peers=peers)
            else:
                self.base_say('recheck', round(1000 * checking), 1000)

        def stop():
            return self.stopping or self.base_run is not run
        try:
            found, torrent, _, _ = self.p2p.fetch('magnet:?xt=urn:btih:' + h, 'catalog', d, tell, stop, skip=lambda n, size: self.base_same(have, n, size), room=room)
        except InterruptedError as e:
            raise Stopped from e
        except OSError as e:
            log.warning('the catalog: %r', e)
            raise self.Fail('link_failed') from e
        except self.Fail:
            raise
        except Exception as e:  # of the p2p part, which is imported only where libtorrent is
            code = {'NoPeers': 'link_no_peers', 'NoFiles': 'database_damaged'}.get(type(e).__name__)
            if not code:
                log.exception('the catalog')
            raise self.Fail(code or 'link_failed') from e
        return dict(got, torrent=torrent, files={os.path.basename(p): p for p in found.values()})

    # ---------- a site ----------
    def base_site(self, run, url):
        src = self.st.get('source')
        if urllib.parse.urlsplit(url).scheme not in ('http', 'https'):
            raise self.Fail('bad_link')
        self.base_say('find')
        parts = urllib.parse.urlsplit(url).path.endswith('.json')
        known = ((self.pending or {}).get('etag') or src['etag']) if self.cat and src['url'] == url and self.base_whole() else None
        if not parts:
            d = self.base_get(dict(url=url))
            path = os.path.join(d, 'catalog')
            tag = self.pull(run, url, path, lambda done, total: self.base_say('get', done, total), known, room=True)
            if tag is None:
                self.st.merge('source', checked=int(time.time()), error=None)
                return None
            return dict(etag=tag or None, files={'catalog': path})
        raw = self.small(url)
        tag = hashlib.sha256(raw).hexdigest()
        if tag == known:
            self.st.merge('source', checked=int(time.time()), error=None)
            return None
        if self.base_known_bad(tag):
            self.st.merge('source', checked=int(time.time()))
            return None
        d, have, files = self.base_get(dict(url=url, tag=tag)), self.base_have(), self.base_manifest(raw)
        want = [x for x in files if not self.base_same(have, x['path'], x['size'])]
        total, came = sum(x['size'] for x in want), {}
        self.base['reused'] = sum(x['size'] for x in files) - total
        here = sum(os.path.getsize(p) for x in want if os.path.exists(p := os.path.join(d, x['path'])))
        self.base_room(max(0, total - here) + total // 20)
        with open(os.path.join(d, 'manifest.json'), 'wb') as f:
            f.write(raw)

        def one(x):
            path = os.path.join(d, x['path'])

            def tell(done, _):
                came[x['path']] = done
                self.base_say('get', sum(came.values()), total, parts=[sum(came.get(y['path'], 0) >= y['size'] for y in want), len(want)])
            if os.path.exists(path + '.ok'):
                return tell(x['size'], 0)
            self.pull(run, urllib.parse.urljoin(url, urllib.parse.quote(x['path'])), path, tell, size=x['size'])
            if sha(path) != x['sha256']:
                os.remove(path)
                raise self.Fail('database_damaged')
            open(path + '.ok', 'w').close()
        with concurrent.futures.ThreadPoolExecutor(TOGETHER) as pool:
            work = [pool.submit(one, x) for x in want]
            try:
                for w in concurrent.futures.as_completed(work):
                    w.result()
            except BaseException:
                for w in work:
                    w.cancel()
                raise
        return dict(etag=tag, files={'manifest.json': os.path.join(d, 'manifest.json'), **{x['path']: os.path.join(d, x['path']) for x in want}})

    def small(self, url):
        """A manifest"""
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=dict(self.UA)), timeout=60) as r:
                raw = r.read((32 << 20) + 1)
        except urllib.error.HTTPError as x:
            raise self.link_error(x) from x
        except (OSError, ValueError, http.client.HTTPException) as x:
            raise self.Fail('link_failed') from x
        if len(raw) > 32 << 20:
            raise self.Fail('database_damaged')
        return raw

    def link_error(self, x):
        return self.Fail('link_busy' if x.code in (408, 425, 429) or x.code >= 500 else 'link_http', status=x.code)

    def pull(self, run, url, path, tell, known=None, size=None, room=False):
        """One file from a site, from where the last attempt stopped, if the site can do that and the file is still the same. Returns its mark ('' if it has none), None: nothing new."""
        note, short = path + '.note', 0
        while True:
            self.base_stop(run)
            at, was, before = 0, {}, os.path.getsize(path) if os.path.exists(path) else 0
            if before:
                try:
                    was, at = json.load(open(note, encoding='utf-8')), before
                except (OSError, ValueError):
                    pass
            if was.get('total') and before == was['total'] and (size in (None, before)):
                tell(before, before)
                return was.get('etag') or ''
            headers = dict(self.UA)
            if at and was.get('same'):
                headers.update({'Range': f'bytes={at}-', 'If-Range': was['same']})
            elif known:
                headers['If-None-Match'] = known
            n = at
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
                    length = int(r.headers.get('Content-Length') or 0)
                    if r.status != 206 or not (r.headers.get('Content-Range') or '').startswith(f'bytes {at}-'):
                        n = at = 0
                        tag = r.headers.get('ETag') or ''
                        was = dict(etag=tag, same=tag if tag and not tag.startswith('W/') else r.headers.get('Last-Modified'), total=length)
                        with open(note, 'w', encoding='utf-8') as f:
                            json.dump(was, f)
                    total = at + length if length else 0
                    if room:
                        self.base_room(length * 21 // 20)
                    with open(path, 'ab' if at else 'wb') as f:
                        while b := r.read1(1 << 20):
                            f.write(b)
                            n += len(b)
                            tell(n, total)
                            self.base_stop(run)
                if total and n < total or size not in (None, n):
                    if size is not None and n > size:
                        os.remove(path)
                        raise self.Fail('database_damaged')
                    raise OSError(f'cut off at {n} of {total or size}')
                if not total:
                    with open(note, 'w', encoding='utf-8') as f:
                        json.dump(dict(was, total=n), f)
                return was.get('etag') or ''
            except urllib.error.HTTPError as x:
                if x.code == 304:
                    return None
                if x.code == 416 and at:
                    os.remove(path)
                    continue
                if (wrong := self.link_error(x)).code == 'link_http':
                    raise wrong from x
                why = wrong
            except (OSError, ValueError, http.client.HTTPException) as x:
                if getattr(x, 'errno', None) == 28:
                    raise self.Fail('base_no_space', need='?', free=0) from x
                why = self.Fail('link_failed')
                why.__cause__ = x
            short = 1 if n > at else short + 1  # it has moved: a short break
            if short > 3:
                raise why
            for _ in range(int(10 * QUICK * short * short)):
                self.base_stop(run)
                time.sleep(.1)

    # ---------- a file ----------
    def base_file(self, run, where):
        """Sent through the page into incoming/up, or a path on this server: a file, a manifest.json or the folder with it."""
        up = where == 'up'
        where = self.big('up') if up else where
        try:
            if up:
                names = [n for n in sorted(os.listdir(where)) if not n.endswith('.up')]
                if not names:
                    raise FileNotFoundError
                one = next((n for n in names if n.endswith('.json')), names[0] if len(names) == 1 else None)
                if not one:
                    raise self.Fail('base_no_manifest')
                where = os.path.join(where, one)
            elif os.path.isdir(where):
                where = os.path.join(where, 'manifest.json')
            if where.endswith('.json'):
                named = self.base_folder(where)
            else:
                open(where, 'rb').close()
                named = {'catalog': where}
        except OSError as x:
            raise self.Fail('base_no_file', path=self.big('up') if up else where) from x
        return dict(etag=None, files=self.base_bring(run, named, move=up))

    def base_folder(self, man):
        """{name: path} of a catalog in parts: only what its manifest names"""
        d = os.path.dirname(man)
        with open(man, 'rb') as f:
            files = self.base_manifest(f.read(32 << 20))
        have, out = self.base_have(), {'manifest.json': man}
        if os.path.exists(man[:-5] + '.sig'):
            out['manifest.sig'] = man[:-5] + '.sig'
        for x in files:
            if not self.base_same(have, x['path'], x['size']):
                out[x['path']] = os.path.join(d, x['path'])
        missing = [n for n, p in out.items() if not os.path.isfile(p)]
        if missing:
            raise self.Fail('base_parts', n=len(missing), name=missing[0])
        return out

    def base_bring(self, run, named, move=False):
        """Files of this server into the folder of the download: without a copy, if they are on the same disk."""
        names = list(named.values())
        d, out = self.base_get(dict(files=sorted(names))), {}
        total, done = sum(map(os.path.getsize, names)), 0
        for key, n in named.items():
            to = out[key] = os.path.join(d, key)
            if os.path.exists(to):
                os.remove(to)
            try:
                os.replace(n, to) if move else os.link(n, to)
            except OSError:
                self.base_room(os.path.getsize(n))
                with open(n, 'rb') as a, open(to, 'wb') as b:
                    while x := a.read(4 << 20):
                        b.write(x)
                        done += len(x)
                        self.base_say('copy', done, total)
                        self.base_stop(run)
        return out

    # ---------- the parts ----------
    def base_manifest(self, raw):
        """[{path, size, sha256}]. It comes from outside: only plain names are taken."""
        try:
            files = [dict(path=str(x['path']), size=int(x['size']), sha256=str(x['sha256'])) for x in json.loads(raw)['files']]
        except (ValueError, KeyError, TypeError) as x:
            raise self.Fail('database_damaged') from x
        if not files or any(not PART.fullmatch(x['path']) or x['size'] < 0 for x in files) or len({x['path'] for x in files}) < len(files) or sum(x['path'].endswith(('.sqlite', '.sqlite.gz')) for x in files) != 1:
            raise self.Fail('database_damaged')
        return files

    def base_open(self, run, got, url, kind, apply):
        """Check what has come, open the database, and take it into use or keep it until confirmed."""
        self.base_say('check')
        ready, files, key = self.file('incoming/ready'), got['files'], got.get('key')
        have, packs, about = self.base_have(), [], dict(full=True, gone=[], covers=False)
        made, big = self.file('incoming/made'), self.big('made')  # the small files and the packs
        for d in (made, big):
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d)
        db = os.path.join(made, 'catalog.sqlite')
        try:
            if 'manifest.json' in files:
                with open(files['manifest.json'], 'rb') as f:
                    raw = f.read()
                if key:
                    with open(files['manifest.sig'], 'rb') as f:
                        if not forever.verify(key, raw, f.read(1 << 10)):
                            raise self.Fail('bad_signature')
                for x in self.base_manifest(raw):
                    path = files.get(x['path']) or self.base_same(have, x['path'], x['size']) and have[x['path']]
                    if not path or os.path.getsize(path) != x['size']:
                        raise self.Fail('database_damaged')
                    if x['path'].endswith(('.sqlite', '.gz')):
                        if sha(path) != x['sha256']:
                            raise self.Fail('database_damaged')
                        with open(path, 'rb') as f:
                            self.base_unzip(run, f, x['size'], db)
                    elif x['path'].startswith('covers_') and x['path'].endswith('.tar'):
                        packs.append((x['path'], path))
                about['covers'] = True
                about['rest'] = [x['path'] for x in self.base_manifest(raw) if not x['path'].startswith('covers_')] + ['manifest.json', 'manifest.sig']
            else:
                path = next((p for n, p in files.items() if n.endswith('.tar')), None) or next(iter(files.values()))
                if tarfile.is_tarfile(path):
                    name = f"covers_{hashlib.sha256((got.get('etag') or str(time.time())).encode()).hexdigest()[:12]}.tar"
                    self.base_archive(run, path, key, db, about)
                    packs.append((name, path))
                    about['covers'] = True
                elif key:
                    raise self.Fail('bad_signature')
                else:
                    with open(path, 'rb') as f:
                        self.base_unzip(run, f, os.path.getsize(path), db)
            if about['covers']:
                def tell(part):
                    self.base_say('index', round(1000 * part), 1000)
                    self.base_stop(run)
                read_index(made + '/covers.db', packs, self.file('base/covers.db'), None if about['full'] else about['gone'], tell)
            self.base_say('open')
            cat = Catalog(db)
        except BadCatalog as x:
            self.base_spoil(files)
            raise self.Fail(x.code, **x.params) from x
        except (EOFError, ValueError, KeyError, tarfile.TarError, sqlite3.Error, OSError) as x:
            log.warning('catalog: %r', x)
            self.base_spoil(files)
            raise self.Fail('base_no_space' if getattr(x, 'errno', None) == 28 else 'database_damaged', **(dict(need='?', free=0) if getattr(x, 'errno', None) == 28 else {})) from x
        except self.Fail:
            self.base_spoil(files)
            raise
        self.base_stop(run)
        if not cat.editions:
            raise self.Fail('no_audio')
        for name, path in packs:
            if os.path.dirname(path) not in (self.big('files'), self.big('ready')):  # those in use stay where they are
                os.replace(path, os.path.join(big, name))
        if got.get('torrent') and about['covers']:
            for n in about.get('rest', []):
                os.replace(files[n], os.path.join(big, n))
            with open(made + '/catalog.torrent', 'wb') as f:
                f.write(got['torrent'])
        about['etag'] = got.get('etag')
        about['files'] = [n for n, _ in packs] + (about.get('rest', []) if got.get('torrent') else [])
        if not about['full']:  # on top of what is here
            about['files'] += os.listdir(self.big('files')) if os.path.isdir(self.big('files')) else []
        with open(made + '/about.json', 'w', encoding='utf-8') as f:
            json.dump(about, f)
        while True:  # the last step changes the module, so it waits for what is being done now
            with self.turn:
                if not self.job_due():
                    self.job = dict(kind='link', stage='check', done=0, total=0)
                    break
            self.base_stop(run)
            time.sleep(.3)
        try:
            self.base_say('take')
            shutil.rmtree(ready, ignore_errors=True)
            waited = self.big('ready')
            for n in os.listdir(waited) if os.path.isdir(waited) else []:  # packs of a version that has not been taken into use: some are in this one too
                if n in about['files'] and not os.path.exists(os.path.join(big, n)):
                    os.replace(os.path.join(waited, n), os.path.join(big, n))
            shutil.rmtree(waited, ignore_errors=True)
            os.replace(big, waited)
            os.replace(made, ready)
            self.home_clear('get', 'up')
            self.take(cat, ready + '/catalog.sqlite', got.get('etag'))
            name = None if kind == 'url' else self.st.get('source').get('name') or os.path.basename(url)
            self.st.merge('source', kind=kind, file=name, seq=got.get('seq', 0), checked=int(time.time()), error=None, **(dict(url=url) if kind == 'url' else dict(etag=None)))
            if self.st.get('path'):
                self.did(2)
            if self.pending and kind == 'url' and (self.st.get('source')['auto_new'] if apply is None else apply):
                if self.doubtful():
                    log.warning('the new version of the catalog waits for a person: %d recordings of %d are not in it', len(self.pending['gone']), len(self.cat.editions))
                else:
                    self.apply_update()
            self.job = dict(kind='update', stage='wait', done=0, total=0) if self.st.get('todo') else dict(kind='link', finished=int(time.time()))
            self.jobs.put(None)
        except BaseException:
            self.job = None  # the page is told by base_view()
            raise

    def base_spoil(self, files):
        """What cannot be used is not kept for the next attempt."""
        self.home_clear('get', 'up', 'made')
        shutil.rmtree(self.file('incoming/made'), ignore_errors=True)

    def base_unzip(self, run, f, size, to, left=None):
        """f: an open file, packed or not. left: bytes of it, when it is inside an archive"""
        packed = f.read(2) == b'\x1f\x8b'
        f.seek(0)
        n, told = 0, 0
        self.base_room_here(size)
        with open(to, 'wb') as o:
            src = gzip.GzipFile(fileobj=f) if packed else f
            while b := src.read(4 << 20):
                o.write(b)
                n += len(b)
                if n - told > 64 << 20:
                    told = n
                    self.base_room_here(0)
                    self.base_say('unzip', min(f.tell(), size), size)
                    self.base_stop(run)

    def base_archive(self, run, path, key, db, about):
        """One .tar: the database is taken out of it, the covers stay inside."""
        man = sig = packed = None
        with tarfile.open(path, 'r:') as t:
            for m in t:
                if m.isfile() and m.name == 'manifest.json' and m.size < 32 << 20:
                    man = t.extractfile(m).read()
                elif m.isfile() and m.name == 'manifest.sig' and m.size < 1 << 10:
                    sig = t.extractfile(m).read()
                elif m.isfile() and m.name == 'removed.txt' and m.size < 1 << 26:
                    about['gone'] = t.extractfile(m).read().decode().split('\n')
                elif m.isfile() and m.name == 'db/catalog.sqlite.gz':
                    packed = m
                if man and packed and m.name.startswith('covers/'):
                    break  # they stand last
            if key and not (man and forever.verify(key, man, sig or b'')):
                raise self.Fail('bad_signature')
            man = json.loads(man or b'null')
            if not packed or not isinstance(man, dict):
                raise self.Fail('database_damaged')
            h = hashlib.sha256()
            with t.extractfile(packed) as f:
                while b := f.read(1 << 20):
                    h.update(b)
                if h.hexdigest() != next((x.get('sha256') for x in man.get('files', []) if x.get('path') == 'db/catalog.sqlite.gz'), None):
                    raise self.Fail('database_damaged')
                f.seek(0)
                if man.get('kind') == 'update':
                    if not self.cat or self.cat.meta.get('version') != man.get('base_version'):
                        raise self.Fail('update_order', version=str(man.get('base_version')))
                    about['full'] = False
                self.base_unzip(run, f, packed.size, db)

    # ---------- sent through the page ----------
    def sent(self, name, size, mark, at, chunks):
        """A piece of a file. Returns how much of it is here: after a break the page goes on from there. mark: what the file is, by its size and date."""
        if not PART.fullmatch(name):
            raise self.Fail('database_damaged')
        d = self.big('up')
        os.makedirs(d, exist_ok=True)
        path, note = os.path.join(d, name), os.path.join(d, name + '.up')
        try:
            same = open(note, encoding='utf-8').read() == mark
        except OSError:
            same = False
        if not same:
            self.base_room(size)
            open(path, 'wb').close()
            with open(note, 'w', encoding='utf-8') as f:
                f.write(mark)
        here = os.path.getsize(path)
        if chunks is not None and at == here:
            try:
                with open(path, 'ab') as f:
                    for b in chunks:
                        f.write(b)
            except OSError as x:
                if x.errno == 28:
                    raise self.Fail('base_no_space', need=round(size / 1e9, 1), free=0) from x
                raise
            here = os.path.getsize(path)
        elif chunks is not None:
            for _ in chunks:  # it has come before
                pass
        return dict(at=here)

    def sent_all(self, names):
        """Everything is here: what else lies there is of an earlier attempt."""
        d = self.big('up')
        for n in os.listdir(d) if os.path.isdir(d) else []:
            if n not in names:
                os.remove(os.path.join(d, n))
        if not names or any(not os.path.exists(os.path.join(d, n)) for n in names):
            raise self.Fail('base_no_file', path=names[0] if names else '')
        self.st.merge('source', name=names[0] if len(names) == 1 else os.path.commonprefix(names) or names[0])
        self.base_start('up', kind='file')
