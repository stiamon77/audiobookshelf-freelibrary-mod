#!/usr/bin/env python3
"""Free Library: a module for Audiobookshelf.

Runs next to the server as the same user, listens on 127.0.0.1 only and never touches
absdatabase.sqlite: everything goes through the Audiobookshelf API and the library folder.
The settings page lives in the web client and reaches this service through a proxy route.
"""
import base64
import gzip
import hashlib
import http.client
import http.server
import json
import logging
import os
import queue
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from catalog import BadCatalog, Catalog  # noqa: E402
from own import OWN_TABLES, Own  # noqa: E402
from personal import TABLES, WORKER, Personal  # noqa: E402
from stub import voices, write_stub  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = open(os.path.join(HERE, 'VERSION')).read().strip() if os.path.exists(os.path.join(HERE, 'VERSION')) else 'dev'


def notes():
    """What is new in this version, {language: text}"""
    for path in (os.path.join(HERE, 'NOTES.json'), os.path.join(HERE, '..', 'NOTES.json')):
        try:
            x = json.load(open(path, encoding='utf-8'))
            return x.get(VERSION) or next(iter(x.values()), None)
        except (OSError, ValueError):
            pass
    return None


NOTES = notes()
STUB = 'stub.m4b'
MARK = '.free-library'
UA = {'User-Agent': f'abs-free-library/{VERSION}'}
MAX_FILE, MAX_DB = 1 << 30, 4 << 30
log = logging.getLogger('freelib')


class Fail(Exception):
    """An expected refusal. The page turns the code into text in its own language."""
    def __init__(self, code, **params):
        super().__init__(f'{code} {params or ""}')
        self.code, self.params = code, params


# ---------- configuration ----------
def env_file(path):
    out = {}
    try:
        for line in open(path, encoding='utf-8'):
            m = re.match(r'\s*(?:export\s+)?([A-Z_]+)\s*=\s*(.*?)\s*$', line)
            if m:
                out[m[1]] = m[2].strip('"\'')
    except OSError:
        pass
    return out


class Config:
    def __init__(self):
        abs_env = env_file(os.environ.get('FL_ABS_ENV', '/etc/default/audiobookshelf'))
        host = abs_env.get('HOST', '')
        host = '127.0.0.1' if host in ('', '0.0.0.0', '::', '[::]') else f'[{host}]' if ':' in host else host
        base = '/' + abs_env.get('ROUTER_BASE_PATH', '/audiobookshelf').strip('/')
        self.abs = os.environ.get('FL_ABS_URL') or f"http://{host}:{abs_env.get('PORT', '13378')}{base.rstrip('/')}"
        self.abs_config = abs_env.get('CONFIG_PATH', '/usr/share/audiobookshelf/config')
        self.port = int(os.environ.get('FL_PORT', '13379'))
        self.data = os.environ.get('FL_DATA', '/var/lib/abs-free-library')
        self.update_status = os.environ.get('FL_UPDATE_STATUS', '/var/lib/abs-free-library-update/status.json')
        self.archive = os.environ.get('FL_ARCHIVE_URL', 'https://archive.org').rstrip('/')
        self.clients = os.environ.get('FL_CLIENTS', '')
        # for tests on one machine
        self.p2p_peers = [x.rsplit(':', 1) for x in os.environ.get('FL_P2P_PEERS', '').split()]
        self.p2p_trackers = os.environ.get('FL_P2P_TRACKERS', '').split()
        self.p2p_address = os.environ.get('FL_P2P_ADDRESS', '')
        self.poll = float(os.environ.get('FL_POLL', '5'))


# ---------- Audiobookshelf ----------
class Abs:
    def __init__(self, url):
        self.url = url
        self._status = (0, {})

    def call(self, method, path, token=None, body=None, timeout=60):
        headers = {'Content-Type': 'application/json', **UA}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        data = json.dumps(body).encode() if body is not None else b'{}' if method != 'GET' else None
        with urllib.request.urlopen(urllib.request.Request(self.url + path, data, headers, method=method), timeout=timeout) as r:
            raw = r.read()
        try:
            return json.loads(raw)
        except ValueError:
            return raw.decode('utf-8', 'replace')

    def status(self):
        if time.time() - self._status[0] > 60:
            self._status = (time.time(), self.call('GET', '/status', timeout=10))
        return self._status[1]


# ---------- state ----------
DEFAULTS = {
    'key': None, 'key_user': None,
    'source': {'kind': 'url', 'url': '', 'file': None, 'etag': None, 'auto_new': True, 'checked': None, 'error': None},
    'path': '',
    'library': {'name': '', 'icon': 'headphones', 'square': True, 'hide_single': False, 'later_only': False, 'percent': 95},
    'library_id': None, 'sel': None,
    'download': {'all': False, 'fresh': False, 'listen': True, 'space': True, 'min_free_gb': 20},
    'p2p': {'port': 0, 'up_mb': 0, 'down_mb': 0, 'dht': False, 'interface': '', 'proxy_host': '', 'proxy_port': 1080, 'proxy_user': '', 'proxy_password': '', 'at_once': 50},
    'extras': {'ratings': True, 'community': True, 'own': True, 'stops': True, 'stops_own': True, 'stops_common': True},  # stops: at least one of the two
    'one_card': True,  # a book with several recordings stands on the shelves once
    'own_next': -1,  # the next free number for them, counted down
    'own_seen': '',  # books that people have put into the folder themselves, as of the last scan
    'nested_series': True,  # a series that is part of another one stands inside it
    'key_id': None, 'work_key': None, 'made_keys': None, 'stop_tags': {},
    'unfinished': None,  # the book whose files are being changed right now, see settle()
    'stub_voice': None, 'module_auto': True, 'done': [], 'uploaded': 0,
}


class State:
    def __init__(self, folder):
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, 'state.sqlite')
        os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.db.executescript('''
            pragma journal_mode=wal;
            create table if not exists settings (key text primary key, value text);
            create table if not exists items (id integer primary key, abs_id text, state text not null default 'stub', auto integer not null default 1,
              asked integer, evicted integer not null default 0, gone integer not null default 0, error text, error_at integer, got_at integer, meta text,
              uploaded integer not null default 0, stop text not null default '[]', asked_by text);
            create table if not exists files (item integer, n integer, name text, title text, sec real, size integer, primary key (item, n));
        ''' + TABLES + OWN_TABLES)
        have = {r['name'] for r in self.q('pragma table_info(items)')}
        for name, kind in {'meta': 'text', 'uploaded': 'integer not null default 0', 'stop': "text not null default '[]'", 'asked_by': 'text'}.items():  # made by an earlier version
            if name not in have:
                self.q(f'alter table items add column {name} {kind}')

    def q(self, sql, *a):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, a).fetchall()]

    def get(self, key):
        r = self.q('select value from settings where key=?', key)
        d = DEFAULTS[key]
        v = json.loads(r[0]['value']) if r else d
        return {**d, **v} if isinstance(d, dict) and isinstance(v, dict) else v

    def set(self, key, value):
        self.q('insert or replace into settings values (?,?)', key, json.dumps(value, ensure_ascii=False))
        return value

    def merge(self, key, **new):
        with self.lock:
            return self.set(key, {**self.get(key), **new})


class Gate:
    """archive.org may ask to come later (429, 503). Then everybody waits, and fewer go in at once afterwards."""
    def __init__(self):
        self.lock, self.inside, self.limit, self.until = threading.Condition(), 0, 1000, 0

    def enter(self, stop, waits):
        with self.lock:
            while self.inside >= self.limit or time.time() < self.until:
                waits(True)
                self.lock.wait(1)
                if stop():
                    raise InterruptedError
            self.inside += 1
        waits(False)

    def leave(self, good):
        with self.lock:
            self.inside -= 1
            if good and self.limit < 1000:
                self.limit += 1
            self.lock.notify_all()

    def slower(self, seconds):
        with self.lock:
            if time.time() >= self.until:  # the first one to be refused; the others were already on their way
                self.limit = max(1, self.inside // 2)
                log.warning('archive.org asks to wait %d s, then %d at once', seconds, self.limit)
            self.until = max(self.until, time.time() + seconds)


# ---------- the module ----------
class Module(Personal, Own):
    Fail = Fail

    @property
    def current(self):
        """The download of this thread"""
        return self.mine.now

    def __init__(self, cfg):
        self.cfg, self.abs, self.st = cfg, Abs(cfg.abs), State(cfg.data)
        self.locales = {f[:-5]: json.load(open(os.path.join(HERE, 'locales', f), encoding='utf-8')) for f in os.listdir(os.path.join(HERE, 'locales')) if f.endswith('.json')}
        self.cat = self.pending = self.job = None
        self.refused, self.shelves = {}, {}
        self.loading, self.mine, self.hold = {}, threading.local(), 0  # {recording: progress}; every download has its own thread
        self.space, self.speed_lock, self.archive = threading.RLock(), threading.Lock(), Gate()
        self.jobs, self.busy = queue.Queue(), threading.Lock()  # busy: one change of the library folder at a time
        self.low_space, self.library_missing, self.stopping = None, False, False
        self.wake, self.due = threading.Event(), threading.Event()
        self.texts_due, self.blocked, self.applying = set(), set(), False
        self.p2p, self.p2p_error, self.counted, self.next_byte = None, None, {}, 0
        self.counting, self.settle_at, self.settler = threading.Lock(), 0, None
        self.write_auto()
        x = self.st.get('extras')
        if not x['stops'] and (x['stops_own'] or x['stops_common']):  # switched off in an earlier version, which had one switch for both
            self.st.merge('extras', stops_own=False, stops_common=False)
        try:
            if os.path.exists(self.file('catalog.sqlite')):
                self.cat = Catalog(self.file('catalog.sqlite'))
        except BadCatalog as x:
            log.error('catalog: %s', x)

    def supported(self):
        """A build for exactly this Audiobookshelf version was tested and installed. Otherwise leave the server alone:
        its API may have changed. Sharing does not depend on it and goes on."""
        if not self.cfg.clients:
            return True
        try:
            return os.path.exists(os.path.join(self.cfg.clients, self.abs.status()['serverVersion'], '.complete'))
        except (OSError, KeyError, TypeError):
            return False

    def file(self, name):
        return os.path.join(self.cfg.data, name)

    def tr(self, lang=None):
        try:
            lang = lang or self.abs.status().get('language') or 'en'
        except OSError:
            lang = lang or 'en'
        return self.locales.get(lang.lower()) or self.locales.get(lang.split('-')[0].lower()) or self.locales['en']

    def start(self):
        self.clear_aside()
        self.start_p2p()
        for f in (self.job_loop, self.download_loop, self.tick_loop, self.share_loop, self.personal_loop):
            threading.Thread(target=f, daemon=True, name=f.__name__).start()

    def api(self, method, path, body=None, main=False, **k):
        """main: with the administrator's key, needed to change users; see Personal.ensure_worker"""
        work = None if main else self.st.get('work_key')
        key = work or self.st.get('key')
        if not key:
            raise Fail('no_key')
        try:
            return self.abs.call(method, path, key, body, **k)
        except urllib.error.HTTPError as x:
            if x.code == 401 and work:  # the module's own user was deleted: it will be made again
                self.st.set('work_key', None)
                self.due.set()
            if x.code in (401, 403):
                raise Fail('key_rejected') from x
            raise

    # ---------- folder of one recording ----------
    def rel(self, i):
        return f'{i % 100:02d}/{i}'

    def dir(self, i):
        return os.path.join(self.st.get('path'), self.rel(i))

    def rated(self):
        x = self.st.get('extras')
        return x['ratings'] and x['community']

    def write_meta(self, i, tr):
        """Write metadata.json. What an administrator edited in Audiobookshelf stays as edited."""
        e, folder = self.cat.editions.get(i), self.dir(i)
        if not e or not os.path.isdir(folder):
            return
        files = self.st.q('select title,sec from files where item=? order by n', i)
        row = self.st.q('select meta,stop from items where id=?', i)
        new = self.cat.metadata(e, tr, files, self.rated(), self.own(e, i), json.loads(row[0]['stop']) if row else [])
        path = os.path.join(folder, 'metadata.json')
        try:
            old = json.loads(row[0]['meta'])
            now = json.load(open(path, encoding='utf-8'))
        except (OSError, ValueError, TypeError, IndexError):
            old = now = {}

        def same(a, b):
            return sorted(map(str, a)) == sorted(map(str, b)) if isinstance(a, list) and isinstance(b, list) else (a or None) == (b or None)
        out = dict(new)
        for k in new:
            if k == 'tags':
                out[k] = new[k] + [x for x in now.get(k) or [] if x not in (old.get(k) or []) and x not in new[k]]
            elif k != 'chapters' and k in now and not same(now[k], old.get(k)):
                out[k] = now[k]
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        os.replace(path + '.tmp', path)
        self.st.q('update items set meta=? where id=?', json.dumps(new, ensure_ascii=False), i)
        if now.get('tags') and not out['tags']:  # the scanner skips empty lists
            abs_id = self.st.q('select abs_id from items where id=?', i)[0]['abs_id']
            if abs_id:
                self.api('PATCH', f'/api/items/{abs_id}/media', {'tags': []})
                with open(path, 'w', encoding='utf-8') as f:
                    json.dump(out, f, ensure_ascii=False, indent=1)

    def stub_voice(self):
        """What the stand-ins say: in the language of Audiobookshelf, and whether the book comes by itself"""
        try:
            lang = (self.abs.status().get('language') or 'en').split('-')[0].lower()
        except OSError:
            lang = 'en'
        dl = self.st.get('download')
        return f"{lang if lang in voices() else 'en'}-{'wait' if dl['all'] or dl['listen'] else 'ask'}"

    def refresh_stubs(self, voice):
        """Another language or another way of downloading, or stand-ins of a version that had no words"""
        rows = self.st.q("select id from items where state='stub' and gone=0")
        for n, r in enumerate(rows):
            self.step('voices', n, len(rows))
            with self.busy:
                if r['id'] not in self.loading and os.path.isdir(self.dir(r['id'])) and self.st.q('select state from items where id=?', r['id']) == [{'state': 'stub'}]:
                    self.put_stub(r['id'], voice)
        with self.busy:
            self.scan(len(self.st.q('select id from items')))
        self.st.set('stub_voice', voice)

    def put_stub(self, i, voice=None):
        known = self.st.q('select sum(sec) s from files where item=?', i)[0]['s']
        path = os.path.join(self.dir(i), STUB)
        write_stub(path + '.tmp', known or self.cat.editions[i]['seconds'] or 60, voice or self.stub_voice())
        os.replace(path + '.tmp', path)

    # ---------- step 1: key ----------
    def set_key(self, token, key=None):
        if key:
            try:
                me = self.abs.call('GET', '/api/me', key)
            except urllib.error.HTTPError as x:
                raise Fail('key_rejected') from x
            if me.get('type') not in ('root', 'admin'):
                raise Fail('key_not_admin')
        else:
            me = self.abs.call('GET', '/api/me', token)
            made = self.abs.call('POST', '/api/api-keys', token, {'name': self.tr()['key_name'], 'userId': me['id'], 'isActive': True})
            key = made['apiKey']['apiKey']
            self.made_key(made)
        old = self.st.get('key')
        self.st.set('key', key)
        if old and old != key:
            self.drop_old_keys(key)
        self.st.set('key_user', me['username'])
        self.st.set('key_id', me['id'])
        self.due.set()
        self.did(1)

    def made_key(self, answer):
        self.st.set('made_keys', [*self.made_keys(), answer['apiKey']['id']])

    def made_keys(self):
        """The keys this module created. Before 0.7.2 they were not written down, but the key itself tells its id and name."""
        made = self.st.get('made_keys')
        if made is None:
            made = []
            for key in (self.st.get('key'), self.st.get('work_key')):
                try:
                    x = json.loads(base64.urlsafe_b64decode(key.split('.')[1] + '=='))
                    if x['name'] in {n + end for n in (t['key_name'] for t in self.locales.values()) for end in ('', ' 2')} | {'Свободная библиотека', 'Свободная библиотека 2'}:
                        made.append(x['keyId'])
                except (AttributeError, IndexError, KeyError, TypeError, ValueError):
                    pass
            self.st.set('made_keys', made)
        return made

    def drop_old_keys(self, key):
        """A new key replaces the one the module made before."""
        keep, left = {self.key_uuid(k) for k in (key, self.st.get('work_key')) if k}, []
        for i in self.made_keys():
            if i in keep:
                left.append(i)
                continue
            try:
                self.abs.call('DELETE', '/api/api-keys/' + i, key)
            except urllib.error.HTTPError as x:
                if x.code != 404:
                    left.append(i)
            except OSError:
                left.append(i)
        self.st.set('made_keys', left)

    def forget_keys(self):
        """The module is being removed: delete the keys it created. A key that was pasted by hand may be used elsewhere and stays.
        Prints what is to be told: deleted, none, own (a pasted key stays) or left (some could not be deleted)."""
        key = self.st.get('key')
        if not key:
            return 'none'
        try:
            mine = self.abs.call('GET', '/api/api-keys', key)['apiKeys']
        except urllib.error.HTTPError as x:
            if x.code != 401:
                raise
            mine = None  # deleted by hand already
        own, made = self.key_uuid(key), self.made_keys()
        ids = [x['id'] for x in mine or [] if x['id'] in made]
        for i in sorted(ids, key=lambda i: i == own):  # the key in use goes last
            self.abs.call('DELETE', '/api/api-keys/' + i, key)
        self.st.set('made_keys', [])
        self.st.set('work_key', None)
        if own in ids or mine is None:
            for name in ('key', 'key_user', 'key_id'):
                self.st.set(name, None)
            self.st.set('done', [n for n in self.st.get('done') if n != 1])
        if mine is None:
            return 'left' if set(made) - {own} else 'none'
        return 'deleted' if own in ids else 'own'

    def wipe(self):
        """Everything this module made: the library, the user, the files of the books. What it did not put into the folder stays.
        First Audiobookshelf: if it refuses, the files are not touched either."""
        path, lib = self.st.get('path'), self.st.get('library_id')
        if self.st.get('key'):
            if lib:
                try:
                    self.api('DELETE', '/api/libraries/' + lib, main=True, timeout=600)
                except urllib.error.HTTPError as x:
                    if x.code != 404:
                        raise
            for u in self.api('GET', '/api/users', main=True)['users']:
                if u['username'] == WORKER:
                    self.api('DELETE', '/api/users/' + u['id'], main=True)
        elif lib:
            raise Fail('no_key')
        if not path or not os.path.isdir(os.path.join(path, MARK)):
            return 'ok'
        for d in os.listdir(path):
            full = os.path.join(path, d)
            if re.fullmatch(r'\.[0-9a-f]{40}\.parts', d):
                os.remove(full)
            elif re.fullmatch(r'\d\d', d) and os.path.isdir(full):
                for n in os.listdir(full):
                    if n.isdigit() and int(n) % 100 == int(d):
                        shutil.rmtree(os.path.join(full, n))
                if not os.listdir(full):
                    os.rmdir(full)
        self.sweep_own(path)
        shutil.rmtree(os.path.join(path, MARK))
        if os.listdir(path):
            return 'left'
        try:
            os.rmdir(path)
        except OSError:  # the folder above belongs to somebody else
            pass
        return 'ok'

    def remove_library(self, again=True):
        """Back to the steps: the library, its cards and the files of the books go. The key, the catalog, the choice,
        the settings, ratings and stop lists stay, so it can be made again. again: keep an empty folder for that"""
        self.step('erase')
        self.hold = time.time() + 3600  # no new downloads
        try:
            for c in list(self.loading.values()):
                c['cancel'] = True
            for _ in range(300):
                if not self.loading:
                    break
                time.sleep(.2)
            else:
                raise Fail('busy')
            self.released = True  # nobody must be left with rights that hide the books of a library that is gone
            if self.st.get('key'):
                self.sync_users()
            with self.busy:
                for r in self.st.q('select id from items'):
                    self.unshare(r['id'])
                path = self.st.get('path')
                self.wipe()
                self.st.q('delete from items')
                self.st.q('delete from files')
                for k in ('library_id', 'work_key'):
                    self.st.set(k, None)
                self.st.set('path', DEFAULTS['path'])
                self.library_missing, self.low_space, self.refused = False, None, {}
                done = set(self.st.get('done')) - {5}
                try:
                    if again:
                        self.keep_own_folder(path)
                        self.set_folder(path)
                except Fail:  # it holds files of somebody else now: another one is needed
                    done.discard(2)
                self.st.set('done', sorted(done))
        finally:
            self.hold, self.released = 0, False
            self.wake.set()
            self.due.set()

    def leave(self, everything):
        """The button "Delete the module". The rest is done by root, the same way as an update."""
        if everything and self.st.get('library_id'):
            self.remove_library(again=False)
        self.step('leave')
        self.ask_update('purge' if everything else 'uninstall')

    @staticmethod
    def key_uuid(key):
        try:
            return json.loads(base64.urlsafe_b64decode(key.split('.')[1] + '=='))['keyId']
        except (IndexError, KeyError, TypeError, ValueError):
            return None

    def did(self, n):
        self.st.set('done', sorted({*self.st.get('done'), n}))

    # ---------- step 2: catalog and folder ----------
    def check_folder(self, path):
        """The same questions before the button is pressed. Nothing is created."""
        path = self.free_folder(path)
        try:
            if os.path.isdir(path):
                if not os.path.exists(os.path.join(path, MARK)) and os.listdir(path):
                    raise Fail('folder_not_empty')
            elif os.path.lexists(path):
                raise Fail('folder_not_writable')
            while not os.path.isdir(path):
                path = os.path.dirname(path)
        except OSError as x:
            raise Fail('folder_not_writable') from x
        if not os.access(path, os.W_OK | os.X_OK):
            raise Fail('folder_not_writable')

    def free_folder(self, path):
        path = os.path.normpath((path or '').strip())
        if not os.path.isabs(path) or path == '/':
            raise Fail('folder_not_absolute')
        if self.st.get('library_id') and path != self.st.get('path'):
            raise Fail('folder_fixed')
        for lib in self.api('GET', '/api/libraries')['libraries']:
            for f in lib['folders']:
                other = os.path.normpath(f['fullPath'])
                if lib['id'] != self.st.get('library_id') and (path + '/').startswith(other + '/') or (other + '/').startswith(path + '/') and lib['id'] != self.st.get('library_id'):
                    raise Fail('folder_in_library', name=lib['name'])
        return path

    def set_folder(self, path):
        path = self.free_folder(path)
        try:
            fresh = not os.path.isdir(path)
            os.makedirs(path, exist_ok=True)
            if not fresh and not os.path.exists(os.path.join(path, MARK)) and os.listdir(path):
                raise Fail('folder_not_empty')
            os.makedirs(os.path.join(path, MARK), exist_ok=True)
        except OSError as x:
            raise Fail('folder_not_writable') from x
        self.st.set('path', path)

    def load_url(self, url):
        """Download the catalog. Returns False when the source says nothing changed."""
        src = self.st.get('source')
        if urllib.parse.urlsplit(url).scheme not in ('http', 'https'):
            raise Fail('bad_link')
        headers = dict(UA)
        if self.cat and src['etag'] and src['url'] == url:
            headers['If-None-Match'] = src['etag']
        raw = self.file('incoming.raw')
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r, open(raw, 'wb') as f:
                etag, total, n = r.headers.get('ETag'), int(r.headers.get('Content-Length') or 0), 0
                while b := r.read(1 << 18):
                    n += len(b)
                    if n > MAX_FILE:
                        raise Fail('file_too_big')
                    f.write(b)
                    self.step('get', n, total)
        except urllib.error.HTTPError as x:
            if x.code == 304:
                self.st.merge('source', checked=int(time.time()), error=None)
                return False
            raise Fail('link_http', status=x.code) from x
        except (OSError, ValueError) as x:
            raise Fail('link_failed') from x
        self.take(raw, etag)
        self.st.merge('source', kind='url', url=url, file=None, checked=int(time.time()), error=None)
        if self.st.get('path'):
            self.did(2)
        return True

    def take(self, raw, etag=None):
        """Unpack and check a new catalog; use it at once or keep it until confirmed."""
        self.step('check')
        new = self.file('incoming.sqlite')
        try:
            with open(raw, 'rb') as f:
                packed = f.read(2) == b'\x1f\x8b'
            if packed:
                n = 0
                with gzip.open(raw) as f, open(new, 'wb') as o:
                    while b := f.read(1 << 20):
                        n += len(b)
                        if n > MAX_DB:
                            raise Fail('file_too_big')
                        o.write(b)
            else:
                shutil.move(raw, new)
            cat = Catalog(new)
        except BadCatalog as x:
            raise Fail(x.code, **x.params) from x
        except (OSError, EOFError) as x:
            raise Fail('database_damaged') from x
        finally:
            if os.path.exists(raw):
                os.remove(raw)
        if not cat.editions:
            raise Fail('no_audio')
        if self.cat and self.st.get('library_id') and self.library_there():
            if cat.meta['source_id'] != self.cat.meta['source_id']:
                raise Fail('other_source', name=cat.meta.get('name') or cat.meta['source_id'])
            diff = self.diff(cat)
            if any(diff[k] for k in ('fresh', 'changed', 'gone')):
                os.replace(new, self.file('pending.sqlite'))
                self.pending = dict(cat=cat, etag=etag, version=cat.meta['version'], **diff)
                return True
        if self.cat and cat.meta['source_id'] != self.cat.meta['source_id']:  # start over: ids mean other books now
            for r in self.st.q('select id from items'):
                self.unshare(r['id'])
            self.st.q('delete from items')
            self.st.q('delete from files')
            self.st.set('sel', None)
        self.adopt(cat, new, etag)
        return True

    def library_there(self):
        try:
            return self.find_library()
        except (Fail, OSError):
            return True

    def adopt(self, cat, path, etag):
        os.replace(path, self.file('catalog.sqlite'))
        self.cat, self.pending = cat, None
        self.use_trackers()
        self.st.merge('source', etag=etag)

    def diff(self, cat):
        old, new = self.cat.editions, cat.editions
        fresh = [i for i in new if i not in old]
        want = set(cat.wanted(self.st.get('sel'))) if self.st.get('sel') else set()
        return dict(fresh=fresh, take=[i for i in fresh if i in want], gone=[i for i in old if i not in new],
                    changed=[i for i in new if i in old and cat.fingerprint(new[i]) != self.cat.fingerprint(old[i])])

    def check_source(self, apply=False):
        src = self.st.get('source')
        if src['kind'] != 'url' or not src['url']:
            raise Fail('no_link')
        self.load_url(src['url'])
        if apply and self.pending:
            self.apply_update()

    def apply_update(self):
        p = self.pending
        if not p:
            raise Fail('nothing_to_update')
        have = {r['id']: r for r in self.st.q('select * from items')}
        self.adopt(p['cat'], self.file('pending.sqlite'), p['etag'])
        dl = self.st.get('download')
        with self.busy:
            tr = self.tr()
            for i in p['changed']:
                if i in have:
                    self.write_meta(i, tr)
            heard = self.progress() if any(i in have for i in p['gone']) else {}
            drop = [i for i in p['gone'] if i in have and have[i]['state'] == 'stub' and not heard.get(have[i]['abs_id'])]
            for i in p['gone']:  # downloaded or started books stay, only marked
                self.st.q('update items set gone=1 where id=?', i)
            for i in p['fresh']:
                self.st.q('update items set gone=0 where id=?', i)
            self.sync(p['take'], drop, auto=dl['all'] and dl['fresh'], scan=bool(p['changed']))
        log.info('catalog %s: new %d (added %d), changed %d, gone %d', p['version'], len(p['fresh']), len(p['take']), len(p['changed']), len(p['gone']))

    # ---------- steps 3-5: library ----------
    def set_library(self, x):
        lib = dict(name=str(x['name']).strip()[:200], icon=re.sub(r'[^a-z0-9-]', '', str(x['icon'])), square=bool(x['square']),
                   hide_single=bool(x['hide_single']), later_only=bool(x['later_only']), percent=int(x['percent']))
        if not lib['name']:
            raise Fail('no_name')
        if not 50 <= lib['percent'] <= 100:
            raise Fail('bad_percent')
        self.st.set('library', lib)
        if self.st.get('library_id'):
            body = self.library_body()
            del body['provider']
            self.api('PATCH', f"/api/libraries/{self.st.get('library_id')}", body)
        self.did(3)

    def library_body(self):
        x = self.st.get('library')
        return dict(name=x['name'], icon=x['icon'], provider=self.tr()['provider'], settings=dict(
            audiobooksOnly=True, coverAspectRatio=1 if x['square'] else 0, hideSingleBookSeries=x['hide_single'],
            onlyShowLaterBooksInContinueSeries=x['later_only'], markAsFinishedPercentComplete=x['percent'], markAsFinishedTimeRemaining=None,
            metadataPrecedence=['absMetadata'], disableWatcher=True, autoScanCronExpression=None, epubsAllowScriptedContent=False,
            skipMatchingMediaWithAsin=False, skipMatchingMediaWithIsbn=False))

    def set_choice(self, sel):
        if not self.cat:
            raise Fail('no_catalog')
        sel = self.cat.remember(dict(genres=[int(x) for x in sel['genres']], subs=[int(x) for x in sel['subs']], langs=[str(x) for x in sel['langs']],
                                     authors_off=[int(x) for x in sel['authors_off']], books_off=[int(x) for x in sel['books_off']]))
        return sel, self.cat.wanted(sel)

    def preview(self, sel):
        sel, want = self.set_choice(sel)
        have = {r['id']: r for r in self.st.q('select * from items where gone=0')}
        drop = [i for i in have if i not in set(want)]
        return dict(total=len(want), add=len([i for i in want if i not in have]), remove=len(drop), remove_audio=len([i for i in drop if have[i]['state'] == 'audio']))

    def build(self):
        """Step 5, and any later change of the choice: make the library match it."""
        if not self.cat:
            raise Fail('no_catalog')
        if not self.st.get('path'):
            raise Fail('no_folder')
        mark = os.path.join(self.st.get('path'), MARK, 'source')
        try:
            if open(mark, encoding='utf-8').read() != self.cat.meta['source_id']:
                raise Fail('folder_not_empty')
        except OSError:
            os.makedirs(os.path.dirname(mark), exist_ok=True)
            with open(mark, 'w', encoding='utf-8') as f:
                f.write(self.cat.meta['source_id'])
        want = set(self.cat.wanted(self.st.get('sel') or self.cat.everything()))
        if not want:
            raise Fail('nothing_chosen')
        with self.busy:
            self.find_library()
            have = {r['id'] for r in self.st.q('select id from items where gone=0')}
            have = {i for i in have if i not in want or os.path.isdir(self.dir(i))}  # folders removed by hand are made again
            self.sync(sorted(want - have), sorted(have - want), auto=True, scan=True)
        self.did(5)

    def find_library(self):
        if self.st.get('library_id'):
            try:
                self.api('GET', f"/api/libraries/{self.st.get('library_id')}")
                self.library_missing = False
                return True
            except urllib.error.HTTPError as x:
                if x.code != 404:
                    raise
                self.library_missing = True
                self.st.set('library_id', None)
                self.st.q('update items set abs_id=null')
        return False

    def sync(self, add, remove, auto, scan=False):
        tr, path, voice = self.tr(), self.st.get('path'), self.stub_voice()
        if not self.st.q('select id from items limit 1'):
            self.st.set('stub_voice', voice)
        if not self.st.get('library').get('name'):
            self.st.merge('library', name=tr['library_name'])
        rows, stop = {r['id']: r for r in self.st.q('select * from items')}, self.stop_map()
        for n, i in enumerate(remove):
            self.step('remove', n, len(remove))
            self.unshare(i)
            if rows[i]['abs_id']:
                try:
                    self.api('DELETE', f"/api/items/{rows[i]['abs_id']}?hard=1")
                except urllib.error.HTTPError as x:
                    if x.code != 404:
                        raise
            shutil.rmtree(self.dir(i), ignore_errors=True)
            self.st.q('delete from files where item=?', i)
            self.st.q('delete from items where id=?', i)
        for n, i in enumerate(add):
            self.step('stubs', n, len(add))
            if i in rows and i not in remove and os.path.isdir(self.dir(i)):
                self.st.q('update items set gone=0 where id=?', i)
                continue
            os.makedirs(self.dir(i), exist_ok=True)
            self.st.q('insert or replace into items (id,auto,stop) values (?,?,?)', i, int(bool(auto)), stop.get(i, '[]'))
            self.write_meta(i, tr)
            self.put_stub(i, voice)
        if not self.st.get('library_id'):
            self.step('library')
            self.st.set('library_id', self.api('POST', '/api/libraries', {**self.library_body(), 'mediaType': 'book', 'folders': [{'fullPath': path}]})['id'])
            self.library_missing = False
            scan = True
        if add or scan:
            self.scan(len(self.st.q('select id from items')))
        self.wake.set()
        self.due.set()

    def scan(self, total):
        lib = self.st.get('library_id')
        self.step('scan', 0, total)
        self.api('POST', f'/api/libraries/{lib}/scan')
        time.sleep(1)
        until = time.time() + 6 * 3600
        while time.time() < until:
            running = [t for t in self.api('GET', '/api/tasks')['tasks'] if not t.get('isFinished') and (t.get('data') or {}).get('libraryId') == lib]
            if not running:
                break
            self.step('scan', self.api('GET', f'/api/libraries/{lib}/items?limit=1&minified=1').get('total', 0), total)
            time.sleep(2)
        found = {}
        for x in self.api('GET', f'/api/libraries/{lib}/items?limit=0&minified=1', timeout=600)['results']:
            m = re.fullmatch(r'\d\d/(\d+)', x['relPath'].replace('\\', '/'))
            if m:
                found[int(m[1])] = x['id']
        with self.st.lock:
            for r in self.st.q('select id,abs_id from items'):
                if found.get(r['id']) and found[r['id']] != r['abs_id']:
                    self.st.q('update items set abs_id=? where id=?', found[r['id']], r['id'])
        lost = [r['id'] for r in self.st.q('select id from items where abs_id is null and gone=0')]
        if lost:
            log.warning('not in the library after the scan: %s', lost[:20])
            raise Fail('scan_incomplete', n=len(lost))

    # ---------- jobs ----------
    def step(self, stage, done=0, total=0):
        if self.job and threading.current_thread().name == 'job_loop':
            self.job.update(stage=stage, done=done, total=total)

    def put(self, kind, f, *a):
        if not self.supported():
            raise Fail('unsupported')
        if self.job and not self.job.get('error') and not self.job.get('finished'):
            raise Fail('busy')
        self.job = dict(kind=kind, stage='wait', done=0, total=0)
        self.jobs.put((kind, f, a))

    def job_loop(self):
        while True:
            kind, f, a = self.jobs.get()
            try:
                f(*a)
                self.job = dict(kind=kind, finished=int(time.time()))
            except Fail as x:
                log.warning('%s: %s', kind, x)
                self.job = dict(kind=kind, error=x.code, params=x.params)
                if kind in ('link', 'check'):
                    self.st.merge('source', error=x.code, checked=int(time.time()))
            except Exception:
                log.exception('%s failed', kind)
                self.job = dict(kind=kind, error='internal', params={})

    # ---------- downloads ----------
    def waiting(self):
        """Books to download, in order: first those somebody pressed Play on."""
        dl = self.st.get('download')
        return [r['id'] for r in self.st.q(
            "select id from items where state='stub' and gone=0 and abs_id is not null and (asked is not null or (? and auto=1 and evicted=0 and "
            "(error is null or error_at<?))) order by asked is null, asked, error is not null, id", int(dl['all']), int(time.time()) - 6 * 3600)]

    def download_loop(self):
        while True:
            self.wake.wait(30)
            self.wake.clear()
            if self.stopping:
                return
            try:
                if self.cat and self.supported() and time.time() >= self.hold:
                    self.fill()
            except Exception:
                log.exception('download loop')
                time.sleep(30)

    def quit(self):
        """Should this download stop: the module does, or somebody pressed Cancel"""
        return self.stopping or bool(self.mine.now['cancel'])

    def torrents_of(self, i):
        return {h.upper() for m in self.cat.editions[i]['magnets'] for h in re.findall(r'btih:(\w+)', m['link'])}

    def fill(self):
        """Start as many downloads as allowed."""
        limit = self.st.get('p2p')['at_once']
        taken = set().union(*(self.torrents_of(i) for i in list(self.loading) if i in self.cat.editions))
        for i in self.waiting():
            if len(self.loading) >= limit:
                return
            if i in self.loading or i not in self.cat.editions:
                continue
            mine = self.torrents_of(i)
            if mine & taken:  # another book from the same torrent goes first
                continue
            taken |= mine
            e = self.cat.editions[i]
            self.loading[i] = dict(id=i, title=e['book']['title'], done=0, total=self.cat.size(e), speed=0, peers=0, source=None, waits=False, room=False, cancel=False)
            threading.Thread(target=self.download, args=(i, e), daemon=True, name=f'load-{i}').start()

    def download(self, i, e):
        self.mine.now = self.loading[i]
        try:
            how = self.obtain(i, e)
            self.st.q("update items set state='audio',asked=null,evicted=0,error=null,got_at=? where id=?", int(time.time()), i)
            log.info('%s %s: %s', i, e['book']['title'], how)
        except Fail as x:
            if x.code == 'low_space':
                self.low_space = x.params
                self.hold = time.time() + 30
                self.st.q('update items set asked=null where id=?', i)
                return
            log.warning('%s %s: %s', i, e['book']['title'], x)
            self.st.q('update items set asked=null,error=?,error_at=? where id=?', x.code, int(time.time()), i)
        except InterruptedError:
            pass
        except Exception:
            log.exception('%s', i)
            self.st.q("update items set asked=null,error='internal',error_at=? where id=?", int(time.time()), i)
        finally:
            if self.st.get('path'):
                shutil.rmtree(os.path.join(self.st.get('path'), MARK, str(i)), ignore_errors=True)
            self.loading.pop(i, None)
            if self.st.get('unfinished') == i:
                self.settle_at = 0
            self.wake.set()

    def obtain(self, i, e):
        tmp = os.path.join(self.st.get('path'), MARK, str(i))
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        files, how, shares = None, None, []
        if e['magnets'] and e['files']:
            try:
                (files, shares), how = self.from_magnets(i, e, tmp), 'magnet'
            except Fail as x:
                if x.code == 'low_space' or not e['archive']:
                    raise
                log.info('%s: magnet did not work (%s), using archive.org', i, x)
        if not files:
            files, how = self.from_archive(i, e, tmp), 'archive.org'
        with self.busy:
            d = self.dir(i)
            row = self.st.q('select abs_id from items where id=?', i)
            if self.quit() or not row or not os.path.isdir(d):  # cancelled, or removed from the choice meanwhile
                raise InterruptedError
            self.st.set('unfinished', i)
            for f in files:
                os.replace(f.pop('path'), os.path.join(d, f['name']))
            self.st.q('delete from files where item=?', i)
            for n, f in enumerate(files):
                self.st.q('insert into files values (?,?,?,?,?,?)', i, n, f['name'], f['title'], f['sec'], f['size'])
            if os.path.exists(os.path.join(d, STUB)):
                os.replace(os.path.join(d, STUB), os.path.join(tmp, STUB))  # deleted after the scan, see aside()
            for torrent, numbers, edges in shares:  # what came from archive.org is picked up by share_loop
                self.p2p.library = self.st.get('path')
                self.p2p.add(i, torrent, numbers, edges)
            self.write_meta(i, self.tr())
            self.api('POST', f"/api/items/{row[0]['abs_id']}/scan", timeout=600)
            self.st.q("update items set state='audio' where id=?", i)
            self.st.set('unfinished', None)
        return how

    # ---------- p2p ----------
    def p2p_settings(self):
        x = self.st.get('p2p')
        if not x['port']:  # the well-known 6881-6889 are the first to be blocked
            x = self.st.set('p2p', dict(x, port=random.randint(20000, 60000)))
        return dict(x, address=self.cfg.p2p_address or '0.0.0.0')

    def start_p2p(self):
        try:
            from p2p import P2P
            trackers = self.cfg.p2p_trackers or None
            self.p2p = P2P(self.file('torrents'), self.p2p_settings(), trackers, self.cfg.p2p_peers)
            if not trackers:
                self.use_trackers()
            if self.st.get('path'):
                self.p2p.start(self.st.get('path'))
        except ImportError:
            self.p2p_error = 'no_libtorrent'
            log.warning('libtorrent is not installed: no sharing, downloads only from archive.org')
        except Exception:
            self.p2p_error = 'internal'
            log.exception('p2p')

    def use_trackers(self):
        """The catalog may name the trackers, so they can be changed without a new module."""
        own = [x for x in (self.cat.meta.get('trackers') or '').split() if x.startswith('https://')] if self.cat else []
        if own and self.p2p and not self.cfg.p2p_trackers:
            self.p2p.trackers = own

    def share_loop(self):
        """Every downloaded book is shared while it stays on the disk."""
        while True:
            try:
                if self.p2p and self.st.get('path'):
                    known = self.p2p.hashes()
                    for r in self.st.q("select id from items where state='audio' order by id"):
                        if self.stopping:
                            return
                        if r['id'] not in known:
                            try:
                                self.share(r['id'])
                            except OSError as x:  # the others are shared all the same
                                log.warning('%s: not shared: %s', r['id'], x)
                                self.settle_at = min(self.settle_at, time.time() + 300)
                    self.count_uploads()
            except Exception:
                log.exception('share')
            time.sleep(20)

    def share(self, i):
        from p2p import make_torrent
        with self.busy:
            files = [(f['name'], f['size']) for f in self.st.q('select name,size from files where item=? order by n', i)]
            if not files or self.st.q('select state from items where id=?', i) != [{'state': 'audio'}]:
                return
            path = self.st.get('path')
            e = self.cat.editions.get(i) if self.cat else None
            known = [(f['name'], f['size']) for f in e['files']] if e else []
            # the catalog may know the files under other names: with them the hash is the same as everybody's
            names = [n for n, _ in (known if [s for _, s in known] == [s for _, s in files] else files)]
            torrent = make_torrent(os.path.join(path, f'{i % 100:02d}'), str(i), files, names)
            self.p2p.library = path
            self.p2p.add(i, torrent, {n: f'{self.rel(i)}/{name}' for n, (name, _) in enumerate(files)})

    def unshare(self, i):
        if self.p2p:
            self.count_uploads()
            self.p2p.drop(i)
            self.counted.pop(i, None)

    def count_uploads(self):
        """libtorrent counts from its own start; the total over all time is kept here."""
        with self.counting:  # the page and the sharing ask at the same time
            rows, total = self.p2p.view()
            for i, r in rows.items():
                new = r['uploaded'] - self.counted.get(i, 0)
                if new > 0:
                    self.st.q('update items set uploaded=uploaded+? where id=?', new, i)
                    self.st.set('uploaded', self.st.get('uploaded') + new)
                self.counted[i] = r['uploaded']
        return rows, total

    def set_p2p(self, x):
        old = self.st.get('p2p')
        new = dict(old, port=int(x['port']), up_mb=round(float(x['up_mb']), 3), down_mb=round(float(x['down_mb']), 3), dht=bool(x['dht']),
                   at_once=min(200, max(1, int(x.get('at_once') or old['at_once']))), interface=str(x['interface']), proxy_host=str(x['proxy_host']).strip(), proxy_port=int(x['proxy_port'] or 0), proxy_user=str(x['proxy_user']).strip())
        if x.get('proxy_password') is not None:
            new['proxy_password'] = str(x['proxy_password'])
        if not new['proxy_host']:
            new['proxy_user'] = new['proxy_password'] = ''
        if not 1024 <= new['port'] <= 65535 or new['proxy_host'] and not 1 <= new['proxy_port'] <= 65535:
            raise Fail('bad_port')
        if min(new['up_mb'], new['down_mb']) < 0:
            raise Fail('bad_speed')
        if new['interface'] and new['interface'] not in self.interfaces():
            raise Fail('no_interface', name=new['interface'])
        if re.search(r'[\s,]', new['proxy_host']):
            raise Fail('bad_proxy')
        self.st.set('p2p', new)
        if self.p2p:
            self.p2p.apply(self.p2p_settings())
        self.wake.set()

    @staticmethod
    def interfaces():
        try:
            return sorted(x for x in os.listdir('/sys/class/net') if x != 'lo')
        except OSError:
            return []

    def transfers(self):
        """Everything the monitor shows."""
        x = self.st.get('p2p')
        settings = {k: v for k, v in x.items() if k != 'proxy_password'}
        rows, total = self.count_uploads() if self.p2p else ({}, {})
        items = {r['id']: r for r in self.st.q("select id,uploaded from items where state='audio'")}
        try:
            from p2p import is_vpn
            vpn = [i for i in self.interfaces() if is_vpn(i)]
        except ImportError:  # no libtorrent
            vpn = []
        item = {r['id']: r['abs_id'] for r in self.st.q("select id,abs_id from items where state='stub'")}
        about = lambda i: dict(id=i, item=item.get(i), title=e['book']['title'], who=', '.join(e['readers'][:3])) if (e := self.cat and self.cat.editions.get(i)) else dict(id=i, item=None, title=str(i), who='')  # noqa: E731
        size = lambda i: round(self.cat.size(self.cat.editions[i])) if self.cat and i in self.cat.editions else 0  # noqa: E731
        loading = [dict(about(i), state='wait' if c['waits'] else 'loading', **self.now(c)) for i, c in sorted(self.loading.items())]
        waiting = [i for i in self.waiting() if i not in self.loading]
        shared = [dict(about(i), total=items[i]['uploaded'], **{k: r[k] for k in ('state', 'up', 'peers')}) for i, r in rows.items() if i in items]
        shared += [dict(about(i), total=items[i]['uploaded'], state='preparing', up=0, peers=0) for i in items if i not in rows] if self.p2p else []
        shared.sort(key=lambda r: (-r['up'], -r['peers'], -r['total'], r['title']))
        failed = [dict(about(r['id']), state='failed', error=r['error']) for r in self.st.q("select id,error from items where state='stub' and error is not null order by error_at desc limit 200")]
        return dict(settings=settings, has_password=bool(x['proxy_password']), interfaces=self.interfaces(), vpn=vpn, error=self.p2p_error, total=total,
                    uploaded=self.st.get('uploaded'), down=sum(c['speed'] for c in loading), loading=loading,
                    queued=[dict(about(i), state='queued', size=size(i)) for i in waiting[:200]], queued_count=len(waiting), queued_size=sum(size(i) for i in waiting),
                    failed=failed, shared=shared[:200], shared_count=len(shared))

    @staticmethod
    def now(c):
        left = max(0, c['total'] - c['done'])
        return dict({k: c[k] for k in ('done', 'total', 'source', 'peers')}, speed=round(c['speed'] or 0), left=left, eta=round(left / c['speed']) if c['speed'] else None)

    def from_magnets(self, i, e, tmp):
        self.room(i, sum(f['size'] or 0 for f in e['files']))
        if self.p2p is None:
            raise Fail('no_libtorrent')
        from p2p import NoPeers
        want = {f['name']: f['size'] for f in e['files']}
        whole = [[m] for m in e['magnets'] if m['part'] is None]
        parts = [m for m in e['magnets'] if m['part'] is not None]
        for group in whole + ([parts] if parts else []):
            got, shares = {}, []
            try:
                for n, m in enumerate(group):
                    have = sum(want[x] for x in got)
                    files, torrent, numbers, edges = self.p2p.fetch(
                        m['link'], {k: v for k, v in want.items() if k not in got}, os.path.join(tmp, f't{n}'),
                        lambda d, speed, peers: self.current.update(done=have + d, speed=speed, peers=peers, source='p2p'), self.quit)
                    got.update(files)
                    shares.append((torrent, numbers, edges))
            except NoPeers:
                pass
            if len(got) == len(want):
                # on the disk the chapters have our own names; for everybody else the torrent stays as it was
                ours = {f['name']: own_name(n, f['name']) for n, f in enumerate(e['files'])}
                shares = [(torrent, {k: f'{self.rel(i)}/{ours[name]}' for name, k in numbers.items()}, edges) for torrent, numbers, edges in shares]
                return [dict(name=ours[f['name']], title=f['title'], size=f['size'], path=got[f['name']], sec=f['sec'] or self.seconds(got[f['name']])) for f in e['files']], shares
        raise Fail('nobody_shares')

    def archive_files(self, e):
        if not e['archive']:
            raise Fail('no_source')
        out = []
        for a in e['archive']:
            by = {}
            info = self.from_site(f"{self.cfg.archive}/metadata/{urllib.parse.quote(a['id'])}", 90, lambda r: json.loads(r.read()))
            for f in info.get('files', []):
                by.setdefault(f.get('format'), []).append(f)
            fs = sorted(by.get('64Kbps MP3' if e['kbps'] == 64 else '128Kbps MP3') or by.get('VBR MP3') or by.get('64Kbps MP3') or by.get('128Kbps MP3') or [],
                        key=lambda f: [int(x) if x.isdigit() else x.lower() for x in re.split(r'(\d+)', f['name'])])
            if not fs:
                raise Fail('archive_no_mp3')
            if a['item']:
                if len(fs) != a['of']:
                    raise Fail('archive_unclear')
                fs = [fs[a['item'] - 1]]
            for f in fs:
                title = re.sub(r'^\d+\s*[-–.]\s*', '', f.get('title') or '').strip()[:255]
                out.append(dict(url=f"{self.cfg.archive}/download/{urllib.parse.quote(a['id'])}/{urllib.parse.quote(f['name'])}", size=int(f['size']), sha1=f['sha1'], title=title or None))
        return out

    def from_archive(self, i, e, tmp):
        files, known = self.archive_files(e), e['files']
        if known and [f['size'] for f in files] != [f['size'] for f in known]:
            raise Fail('archive_changed')
        total = sum(f['size'] for f in files)
        self.current.update(total=total, source='archive.org')
        self.room(i, total)
        done = 0
        for n, f in enumerate(files):
            f['name'] = own_name(n, known[n]['name'] if known else '.mp3')
            f['path'] = os.path.join(tmp, f['name'])
            self.fetch(f, lambda x, speed: self.current.update(done=done + x, speed=speed))
            done += f['size']
            f['sec'] = self.seconds(f['path'])
        real, plan = sum(f['sec'] or 0 for f in files), e['seconds']
        if plan and real and abs(real - plan) > max(30, .03 * plan):
            raise Fail('wrong_length')
        return files

    def fetch(self, f, progress):
        def save(r):
            h, got, mark, seen, speed = hashlib.sha1(), 0, time.time(), 0, self.current.get('speed') or 0
            with open(f['path'], 'wb') as o:
                while b := r.read(1 << 16):
                    if self.quit():
                        raise InterruptedError
                    o.write(b)
                    h.update(b)
                    got += len(b)
                    self.slow_down(len(b))
                    if time.time() - mark >= 1:
                        now = (got - seen) / (time.time() - mark)
                        speed, mark, seen = now if not speed else .7 * speed + .3 * now, time.time(), got
                    progress(got, speed)
            if h.hexdigest() != f['sha1']:
                raise ValueError('checksum differs')
        self.from_site(f['url'], 120, save)

    def from_site(self, url, timeout, use):
        """archive.org: four tries, and patience when it asks for it."""
        n = refused = 0
        while n < 4 and refused < 60:
            self.archive.enter(self.quit, lambda x: self.current.update(waits=x, **({'speed': 0} if x else {})))
            good, wait = False, 3 * (n + 1)
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                    out = use(r)
                good = True
                return out
            except InterruptedError:
                raise
            except (OSError, ValueError, http.client.HTTPException) as x:
                if getattr(x, 'code', None) in (429, 503):
                    after = x.headers.get('Retry-After') or ''
                    self.archive.slower(min(900, int(after)) if after.isdigit() else 60)
                    refused, wait = refused + 1, 0
                else:
                    log.warning('%s: %s', url, x)
                    n += 1
            finally:
                self.archive.leave(good)
            self.nap(wait)
        raise Fail('archive_down')

    def slow_down(self, n):
        """The download limit also holds for archive.org."""
        limit = self.st.get('p2p')['down_mb'] * 1e6
        if not limit:
            return
        with self.speed_lock:  # one queue for all downloads
            mine = self.next_byte = max(self.next_byte, time.time() - .5) + n / limit
        while (left := mine - time.time()) > 0:
            self.nap(min(left, 1))

    def nap(self, s):
        time.sleep(s)
        if self.quit():
            raise InterruptedError

    def seconds(self, path):
        exe = shutil.which('ffprobe') or os.path.join(self.cfg.abs_config, 'ffprobe')
        try:
            return float(subprocess.run([exe, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path], capture_output=True, text=True, timeout=120).stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None

    # ---------- space ----------
    def progress(self):
        """{abs item id: [progress of every user]}"""
        out = {}
        for u in self.api('GET', '/api/users')['users']:
            for p in self.api('GET', f"/api/users/{u['id']}").get('mediaProgress', []):
                out.setdefault(p.get('libraryItemId'), []).append(p)
        return out

    def free(self):
        return shutil.disk_usage(self.st.get('path')).free

    def floor(self):
        return self.st.get('download')['min_free_gb'] * 1e9 if self.st.get('download')['space'] else 1e9

    def room(self, i, need):
        """Make room for a download. Only finished books give way to it."""
        with self.space:
            others = sum(max(0, c['total'] - c['done']) for c in list(self.loading.values()) if c['room'] and c['id'] != i)  # promised to them
            target = self.floor() + need * 1.02 + others
            if self.free() < target and self.st.get('download')['space']:
                self.make_room(target, finished_only=True)
            if self.free() < target:
                raise Fail('low_space', need=round(need / 1e6), free=round(max(0, self.free() - others) / 1e6), reserve=round(self.floor() / 1e6))
            self.low_space = None
            self.current['room'] = True

    def make_room(self, target, finished_only=False):
        prog = self.progress()
        playing = {s.get('libraryItemId') for s in self.api('GET', '/api/sessions/open')['sessions']}
        done, untouched = [], []
        for r in self.st.q("select * from items where state='audio' and abs_id is not null order by got_at"):
            ps = [p for p in prog.get(r['abs_id'], []) if p.get('isFinished') or (p.get('currentTime') or 0) > 0]
            if r['abs_id'] in playing:
                continue
            if not ps:
                untouched.append((r['got_at'] or 0, r))
            elif all(p.get('isFinished') for p in ps):
                done.append((max(p.get('finishedAt') or p.get('lastUpdate') or 0 for p in ps), r))
        queue_ = [r for _, r in sorted(done, key=lambda x: x[0])] + ([] if finished_only else [r for _, r in sorted(untouched, key=lambda x: x[0])])
        for r in queue_:  # a book somebody is in the middle of is never touched
            if self.free() >= target:
                break
            self.evict(r)

    def evict(self, r):
        i = r['id']
        if not self.cat or i not in self.cat.editions:
            return
        with self.busy:
            self.to_stub(i, r['abs_id'])
        log.info('%s: audio removed', i)

    def to_stub(self, i, abs_id):
        """The stand-in instead of the audio. Call it with `busy` held."""
        self.st.set('unfinished', i)
        self.unshare(i)
        self.put_stub(i)
        try:
            self.aside(i, [f['name'] for f in self.st.q('select name from files where item=?', i)])
            self.st.q("update items set state='stub',evicted=1,asked=null where id=?", i)
            self.api('POST', f'/api/items/{abs_id}/scan', timeout=600)
        finally:
            shutil.rmtree(self.aside(i), ignore_errors=True)
        self.st.set('unfinished', None)

    # ---------- files and what Audiobookshelf knows of them ----------
    def aside(self, i, names=()):
        """Move files of a book out of its folder; they are deleted only after the scan. Audiobookshelf recognizes a file by its path
        and then by its inode number, and a disk gives the number of a deleted file to the next new one: metadata.json, written
        right after the stand-in was deleted, was taken for it, and the stand-in stayed in the book as one more track."""
        folder = os.path.join(self.st.get('path'), MARK, str(i))
        if names:
            os.makedirs(folder, exist_ok=True)
        for name in names:
            try:
                os.replace(os.path.join(self.dir(i), name), os.path.join(folder, name))
            except FileNotFoundError:
                pass
        return folder

    def clear_aside(self):
        """Parts of downloads that were interrupted by a restart"""
        mark = os.path.join(self.st.get('path'), MARK)
        if self.st.get('path') and os.path.isdir(mark):
            for name in os.listdir(mark):
                if name.isdigit():
                    shutil.rmtree(os.path.join(mark, name), ignore_errors=True)

    def settle(self):
        """Do the notes of the module, the disk and Audiobookshelf agree? They may not after a power cut in the middle of a change,
        when files were deleted by hand, and after the versions before 0.11.5, which could leave the stand-in among the tracks."""
        if not self.cat or not os.path.isdir(os.path.join(self.st.get('path') or '/nowhere', MARK)):
            return
        lib = self.st.get('library_id')
        known = {x['id']: x['media'].get('numAudioFiles') for x in self.api('GET', f'/api/libraries/{lib}/items?limit=0&minified=1', timeout=600)['results']}
        for r in self.st.q('select id,abs_id from items where abs_id is not null order by id'):
            if self.stopping:
                return
            i = r['id']
            if r['abs_id'] in known and i in self.cat.editions and i not in self.loading:
                try:
                    self.settle_one(i, r['abs_id'], known[r['abs_id']])
                except (OSError, Fail) as x:
                    log.warning('%s: files could not be put in order: %s', i, x)
        if self.st.get('unfinished') and not self.st.q('select 1 from items where id=?', self.st.get('unfinished')):
            self.st.set('unfinished', None)

    def settle_one(self, i, abs_id, count):
        with self.busy:
            row, d = self.st.q('select state from items where id=?', i), self.dir(i)
            if not row or i in self.loading or not os.path.isdir(d):
                return
            files = self.st.q('select name,size from files where item=? order by n', i)

            def there(name, size=None):
                path = os.path.join(d, name)
                return os.path.isfile(path) and (size is None or os.path.getsize(path) == size)
            whole, stub = bool(files) and all(there(f['name'], f['size']) for f in files), there(STUB)
            state, open_ = row[0]['state'], self.st.get('unfinished') == i
            if whole and (state == 'audio' or open_ or not stub):
                now = 'audio'
            else:
                now = 'stub'
            names = [f['name'] for f in files] if now == 'audio' else [STUB]
            if now == state and stub == (now == 'stub') and count in (len(names), None) and not open_:
                return
            # an audio file that somebody has put beside ours stays; what an interrupted download has left does not
            ours = {STUB, *(f['name'] for f in files)} | {n for n in os.listdir(d) if open_ and re.fullmatch(r'\d{3,}\.\w+', n)}
            log.info('%s: putting in order (%s, files: %s, stand-in: %s, tracks in Audiobookshelf: %s)', i, state, whole, stub, count)
            if now == 'stub' and (state != 'stub' or not stub):
                self.to_stub(i, abs_id)
            else:
                self.st.set('unfinished', i)
                try:
                    if now == 'audio' and stub:
                        self.aside(i, [STUB])
                    self.api('POST', f'/api/items/{abs_id}/scan', timeout=600)
                finally:
                    shutil.rmtree(self.aside(i), ignore_errors=True)
                self.st.q('update items set state=?,asked=null,error=null where id=?', now, i)
            self.settle_tracks(i, abs_id, names, ours)
            self.st.set('unfinished', None)

    def settle_tracks(self, i, abs_id, names, ours):
        """Audiobookshelf forgets a track only when its file disappears, so the ones too many get a file and lose it again."""
        def scan():
            self.api('POST', f'/api/items/{abs_id}/scan', timeout=600)

        def tracks():
            return [a['metadata']['filename'] for a in self.api('GET', f'/api/items/{abs_id}?expanded=1')['media']['audioFiles']]
        have, d = tracks(), self.dir(i)
        names = names + [n for n in dict.fromkeys(have) if n not in names and n not in ours and os.path.exists(os.path.join(d, n))]
        if sorted(have) == sorted(names):
            return
        extra, twice = set(have) - set(names), {n for n in names if have.count(n) > 1}
        try:
            for n in extra:
                if os.path.basename(n) == n and not os.path.exists(os.path.join(d, n)):
                    write_stub(os.path.join(d, n), 60)
            if extra:
                scan()
            self.aside(i, [*extra, *twice])
            scan()
            for n in twice:
                os.replace(os.path.join(self.aside(i), n), os.path.join(d, n))
            if twice or set(names) - set(have):
                scan()
        finally:
            for n in twice:  # whatever happens, the audio goes back
                if not os.path.exists(os.path.join(d, n)) and os.path.exists(os.path.join(self.aside(i), n)):
                    os.replace(os.path.join(self.aside(i), n), os.path.join(d, n))
            shutil.rmtree(self.aside(i), ignore_errors=True)
        if sorted(tracks()) != sorted(names):
            log.warning('%s: Audiobookshelf still has other tracks: %s', i, tracks())

    def watch_files(self):
        """After the start, then every six hours; sooner when a change of files has failed."""
        if time.time() < self.settle_at or self.settler and self.settler.is_alive():
            return
        self.settle_at = time.time() + 6 * 3600

        def work():
            try:
                self.settle()
            except Exception as x:
                log.warning('files: %s', x, exc_info=not isinstance(x, (Fail, OSError)))
                self.settle_at = time.time() + 600
        self.settler = threading.Thread(target=work, daemon=True, name='settle')
        self.settler.start()

    # ---------- watch ----------
    def tick_loop(self):
        last_space = 0
        while True:
            time.sleep(self.cfg.poll)
            try:
                if not self.st.get('key') or not self.st.get('library_id') or not self.supported():
                    continue
                dl = self.st.get('download')
                if dl['listen']:
                    ids = {s.get('libraryItemId'): s.get('userId') for s in self.api('GET', '/api/sessions/open', timeout=15)['sessions']}
                    self.refused = {i: t for i, t in self.refused.items() if i in ids}  # cancelled, but the player is still open
                    for r in self.st.q("select id,abs_id from items where state='stub' and gone=0 and asked is null"):
                        if r['abs_id'] in ids and r['abs_id'] not in self.refused:
                            failed = self.st.q('select error_at from items where id=? and error is not null and error_at>?', r['id'], int(time.time()) - 300)
                            if not failed:
                                self.st.q('update items set asked=?,asked_by=?,error=null where id=?', int(time.time()), ids[r['abs_id']], r['id'])
                                self.wake.set()
                if time.time() - last_space > 60:
                    last_space = time.time()
                    self.watch_own()
                    self.watch_files()
                    if dl['space'] and self.free() < self.floor():
                        self.make_room(self.floor())
                    if (voice := self.stub_voice()) != self.st.get('stub_voice'):
                        self.put('voices', self.refresh_stubs, voice)
                    src = self.st.get('source')
                    if src['kind'] == 'url' and src['auto_new'] and src['url'] and (src['checked'] or 0) < time.time() - 6 * 3600:
                        self.put('check', self.check_source, True)
            except Fail as x:
                if x.code != 'busy':
                    log.warning('watch: %s', x)
                    time.sleep(30)
            except OSError as x:
                log.info('watch: Audiobookshelf is not answering (%s)', x)
                time.sleep(15)
            except Exception:
                log.exception('watch')
                time.sleep(60)

    def playing(self):
        """Somebody listened to something in the last five minutes."""
        try:
            sessions = self.api('GET', '/api/sessions/open', timeout=5)['sessions']
        except (Fail, OSError):
            return False
        return any((s.get('updatedAt') or 0) / 1000 > time.time() - 300 for s in sessions)

    # ---------- module updates (done by the root updater, asked for here) ----------
    def write_auto(self):
        with open(self.file('update-auto'), 'w') as f:
            f.write('1' if self.st.get('module_auto') else '0')

    def ask_update(self, action):
        if action not in ('check', 'install', 'uninstall', 'purge'):
            raise Fail('internal')
        path = self.file('update-request')
        with open(path + '.tmp', 'w') as f:
            f.write(action)
        os.replace(path + '.tmp', path)

    def version_note(self, me):
        """For the line with versions at the bottom of the menu, which everybody sees."""
        x = self.update_state()
        return dict(version=VERSION, notes=NOTES, latest=x.get('latest') if x.get('available') else None, latest_notes=x.get('notes') if x.get('available') else None,
                    servers=x.get('servers'), admin=me['type'] in ('root', 'admin'))

    def update_state(self):
        try:
            x = json.load(open(self.cfg.update_status, encoding='utf-8'))
        except (OSError, ValueError):
            x = {}
        return dict(x, version=VERSION, auto=self.st.get('module_auto'), asked=os.path.exists(self.file('update-request')))

    # ---------- what the page shows ----------
    def view(self):
        s, src = self.st, self.st.get('source')
        lib = s.get('library')
        c = s.q("select count(*) n,sum(state='audio') audio,sum(error is not null and state='stub') failed,sum(evicted) evicted,sum(gone) gone,"
                "sum(state='stub' and gone=0 and (asked is not null or (? and auto=1 and evicted=0 and error is null))) waiting from items", int(s.get('download')['all']))[0]
        disk = None
        if s.get('path') and os.path.isdir(s.get('path')):
            d = shutil.disk_usage(s.get('path'))
            disk = dict(free=round(d.free / 1e9, 1), total=round(d.total / 1e9, 1))
        p = self.pending
        return dict(
            has_key=bool(s.get('key')), key_user=s.get('key_user'),
            source={k: src[k] for k in ('kind', 'url', 'file', 'auto_new', 'checked', 'error')},
            catalog=dict(name=self.cat.meta.get('name'), version=self.cat.meta['version'], voices=len(self.cat.editions)) if self.cat else None,
            pending=dict(version=p['version'], fresh=len(p['fresh']), take=len(p['take']), changed=len(p['changed']), gone=len(p['gone'])) if p else None,
            path=s.get('path'), library=dict(lib, name=lib['name'] or self.tr()['library_name']), library_id=s.get('library_id'), library_missing=self.library_missing,
            download=s.get('download'), extras=s.get('extras'), one_card=s.get('one_card'), nested_series=s.get('nested_series'), done=s.get('done'),
            counts={k: v or 0 for k, v in c.items()}, loading=len(self.loading), supported=self.supported(), disk=disk, low_space=self.low_space, job=self.job, module=self.update_state())

    def choice(self, lang):
        if not self.cat:
            raise Fail('no_catalog')
        sel = self.st.get('sel')
        return dict(self.cat.for_page(self.tr(lang)), sel=self.cat.expand(sel) if sel else self.cat.everything())

    def refresh_texts(self):
        """Rewrite metadata.json of every book, for example when ratings are switched."""
        with self.busy:
            tr, rows = self.tr(), self.st.q('select id from items where gone=0')
            for n, r in enumerate(rows):
                self.step('texts', n, len(rows))
                self.write_meta(r['id'], tr)
            self.scan(len(rows))

    # ---------- commands ----------
    def command(self, name, x, token):
        s = self.st
        if name == 'key':
            self.set_key(token, (x.get('key') or '').strip())
        elif name == 'source':
            s.merge('source', auto_new=bool(x.get('auto_new', True)))
            if x.get('path') and x['path'] != s.get('path'):
                self.set_folder(x['path'])
            url = (x.get('url') or '').strip()
            if x.get('kind') == 'url' and url and (url != s.get('source')['url'] or not self.cat or x.get('again')):
                self.put('link', self.load_url, url)
            if self.cat and s.get('path'):
                self.did(2)
        elif name == 'folder':
            return self.check_folder(x.get('path'))
        elif name == 'check':
            self.put('check', self.check_source)
        elif name == 'apply':
            self.put('update', self.apply_update)
        elif name == 'library':
            self.set_library(x)
        elif name == 'preview':
            return self.preview(x)
        elif name == 'choice':
            sel, want = self.set_choice(x)
            if not want:
                raise Fail('nothing_chosen')
            s.set('sel', sel)
            self.did(4)
            if s.get('library_id'):
                self.put('build', self.build)
        elif name == 'build':
            self.put('build', self.build)
        elif name == 'download':
            dl = dict(all=bool(x['all']), space=bool(x['space']), min_free_gb=max(1, int(x['min_free_gb'])))
            dl['fresh'] = dl['all'] and bool(x['fresh'])
            dl['listen'] = not dl['fresh'] and bool(x['listen'])
            if dl['all'] and not s.get('download')['all']:
                s.q('update items set auto=1,error=null')
            s.set('download', dl)
            self.low_space = None
            self.did(6)
            self.wake.set()
        elif name == 'p2p':
            self.set_p2p(x)
        elif name == 'extras':
            before = s.get('extras')
            lists = {k: bool(x.get(k, x['stops'])) for k in ('stops_own', 'stops_common')}
            s.set('extras', dict(ratings=bool(x['ratings']), **{k: bool(x['ratings']) and bool(x[k]) for k in ('community', 'own')}, stops=any(lists.values()), **lists))
            self.did(7)
            self.due.set()
            if any(before[k] != s.get('extras')[k] for k in ('ratings', 'community', 'own')) and s.get('library_id'):
                self.put('texts', self.refresh_texts)
        elif name == 'voices':
            s.set('one_card', bool(x['one_card']))
        elif name == 'series':
            s.set('nested_series', bool(x['nested_series']))
        elif name == 'remove-library':
            self.put('erase', self.remove_library)
        elif name == 'leave':
            self.put('leave', self.leave, bool(x.get('everything')))
        elif name == 'retry':
            s.q('update items set error=null where error is not null')
            self.wake.set()
        elif name == 'module':
            if 'auto' in x:
                s.set('module_auto', bool(x['auto']))
                self.write_auto()
            if x.get('action'):
                self.ask_update(x['action'])
        else:
            raise Fail('internal')
        return self.view()


# ---------- HTTP, 127.0.0.1 only ----------
def handler(mod):
    seen = {}

    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *a):
            pass

        def reply(self, code, body):
            b = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def visitor(self, admin=True):
            """Every request carries the visitor's own Audiobookshelf token. Settings are for administrators only."""
            self.token = token = self.headers.get('Authorization', '')[7:]
            if not token:
                self.reply(401, {'error': 'unauthorized'})
                return None
            k = hashlib.sha256(token.encode()).digest()
            until, me = seen.get(k, (0, None))
            if until < time.time():
                try:
                    me = mod.abs.call('GET', '/api/me', token, timeout=15)
                except urllib.error.HTTPError as x:
                    if x.code in (401, 403, 404):
                        self.reply(401, {'error': 'unauthorized'})
                    else:  # it is starting, or has an error of its own: nobody has to sign in again
                        self.reply(503, {'error': 'abs_down'})
                    return None
                except OSError:
                    self.reply(503, {'error': 'abs_down'})
                    return None
                heard = {p['libraryItemId']: p.get('lastUpdate') or 1 for p in me.get('mediaProgress') or [] if p.get('isFinished') or (p.get('currentTime') or 0) > 300}
                me = dict(heard=heard) | {x: me.get(x) for x in ('id', 'type', 'username', 'permissions', 'librariesAccessible', 'itemTagsSelected')}
                if len(seen) > 1000:
                    seen.clear()
                seen[k] = time.time() + 30, me
            if admin and me['type'] not in ('root', 'admin'):
                self.reply(403, {'error': 'forbidden'})
                return None
            return me

        def run(self, f):
            try:
                self.reply(200, {'ok': True, 'data': f()})
            except Fail as x:
                self.reply(200, {'ok': False, 'error': x.code, 'params': x.params})
            except (OSError, urllib.error.HTTPError) as x:
                log.warning('%s: %s', self.path, x)
                self.reply(200, {'ok': False, 'error': 'abs_down', 'params': {}})
            except Exception:
                log.exception('%s', self.path)
                self.reply(200, {'ok': False, 'error': 'internal', 'params': {}})

        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            if url.path == '/health':  # for the updater: version and whether a restart would disturb anybody
                return self.reply(200, {'version': VERSION, 'busy': bool(mod.loading or mod.job and 'stage' in mod.job or mod.playing())})
            q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
            me = self.visitor(admin=not url.path.startswith('/my/'))
            if not me:
                return
            if url.path == '/my/item':
                self.run(lambda: mod.about(me, q.get('id'), q.get('lang')))
            elif url.path == '/my/voices':
                self.run(lambda: mod.voices(me, q.get('item')))
            elif url.path == '/my/authors':
                self.run(lambda: mod.authors(me))
            elif url.path == '/my/active':
                self.run(lambda: mod.active(me))
            elif url.path == '/my/version':
                self.run(lambda: mod.version_note(me))
            elif url.path == '/my/stops':
                self.run(lambda: mod.stops(me))
            elif url.path == '/my/search':
                self.run(lambda: mod.search(q.get('q', ''), q.get('lang')))
            elif url.path == '/state':
                self.run(mod.view)
            elif url.path == '/transfers':
                self.run(mod.transfers)
            elif url.path == '/choice':
                self.run(lambda: mod.choice(q.get('lang')))
            else:
                self.reply(404, {'error': 'not_found'})

        def do_POST(self):
            n = self.headers.get('Content-Length')
            me = self.visitor(admin=not self.path.startswith('/my/'))
            if not me:
                self.close_connection = True
                return
            if self.path.startswith('/upload'):
                name = (urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('name') or ['?'])[0]
                self.close_connection = True
                return self.run(lambda: self.upload(name))
            if n is None or int(n) > 32 << 20:
                self.close_connection = True
                return self.reply(413, {'error': 'too_big'})
            raw = self.rfile.read(int(n))
            mine = {'/my/rate': mod.rate, '/my/stop': mod.stop, '/my/download': mod.want, '/my/cancel': mod.cancel, '/my/cards': lambda me, x: mod.cards(me, x, token), '/my/remove': mod.remove_files, '/my/hide': mod.hide,
                    '/my/main': mod.main, '/my/uploaded': mod.uploaded, '/my/page': lambda me, x: mod.page(me, x, token), '/my/series': lambda me, x: mod.series_page(me, x, token)}.get(self.path)
            token = self.token
            self.run(lambda: mine(me, json.loads(raw or b'{}')) if mine else mod.command(self.path.strip('/'), json.loads(raw or b'{}'), token))

        def chunks(self):
            n = self.headers.get('Content-Length')
            if n is not None:
                left = int(n)
                while left > 0 and (b := self.rfile.read(min(left, 1 << 18))):
                    left -= len(b)
                    yield b
            elif 'chunked' in self.headers.get('Transfer-Encoding', ''):
                while size := int(self.rfile.readline().split(b';')[0], 16):
                    yield self.rfile.read(size)
                    self.rfile.readline()
                self.rfile.readline()

        def upload(self, name):
            raw, n = mod.file('upload.raw'), 0
            with open(raw, 'wb') as f:
                for b in self.chunks():
                    n += len(b)
                    if n > MAX_FILE:
                        raise Fail('file_too_big')
                    f.write(b)

            def job():
                mod.take(raw)
                mod.st.merge('source', kind='file', file=os.path.basename(name)[:200], etag=None, checked=int(time.time()), error=None)
                if mod.st.get('path'):
                    mod.did(2)
            mod.put('link', job)
            return mod.view()
    return H


def own_name(n, name):
    """001.mp3, 002.mp3: Audiobookshelf takes the order of the chapters from the first digits."""
    return f'{n + 1:03d}{os.path.splitext(name)[1].lower() or ".mp3"}'


def export(cfg):
    """SQL for the catalog's keeper: the files and the magnet link of every book this server shares."""
    st = State(cfg.data)
    try:
        index = json.load(open(os.path.join(cfg.data, 'torrents', 'index.json'), encoding='utf-8'))
    except FileNotFoundError:
        sys.exit('Nothing is shared yet')
    hashes = {int(b): h for h, books in index.items() for b in books}
    cat = Catalog(os.path.join(cfg.data, 'catalog.sqlite'))
    text = lambda v: 'NULL' if v is None else str(v) if isinstance(v, (int, float)) else "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"  # noqa: E731
    n = 0
    print('START TRANSACTION;')
    for r in st.q("select id from items where state='audio' order by id"):
        i = r['id']
        e = cat.editions.get(i)
        if i not in hashes or not e or any(hashes[i] in m['link'].upper() for m in e['magnets']):
            continue
        if not e['files']:
            for f in st.q('select * from files where item=? order by n', i):
                print('INSERT INTO files (edition_id,file_path,sort_order,title,duration_seconds,file_size_bytes,extension,mime_type) VALUES '
                      f"({i},{text(f'{i % 100:02d}/{i}/' + f['name'])},{f['n'] + 1},{text(f['title'])},{round(f['sec'] or 0) or 'NULL'},{f['size']},'mp3','audio/mpeg');")
        print("INSERT INTO book_resources (edition_id,source_name,external_id,external_type,out_api) VALUES "
              f"({i},'magnet','{hashes[i]}','audio','magnet:?xt=urn:btih:{hashes[i]}');")
        n += 1
    print('COMMIT;')
    print(f'-- books: {n}')


def main():
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    os.umask(0o022)
    cfg = Config()
    if sys.argv[1:] == ['--export']:
        return export(cfg)
    mod = Module(cfg)
    if sys.argv[1:] == ['--wipe']:
        return print(mod.wipe())
    if sys.argv[1:] == ['--forget-keys']:  # the last step of the removal
        return print(mod.forget_keys())
    if sys.argv[1:] == ['--release']:  # before the module is removed: nobody must be left with hidden books
        return mod.release() if mod.st.get('key') and mod.st.get('library_id') else None
    mod.start()
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', cfg.port), handler(mod))
    srv.daemon_threads = True

    def stop(*_):
        mod.stopping = True
        threading.Thread(target=srv.shutdown, daemon=True).start()
    import signal
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info('Free Library %s on 127.0.0.1:%d, Audiobookshelf at %s', VERSION, cfg.port, cfg.abs)
    srv.serve_forever()


if __name__ == '__main__':
    main()
