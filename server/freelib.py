#!/usr/bin/env python3
"""Free Library: a module for Audiobookshelf.

Runs next to the server as the same user, listens on 127.0.0.1 only and never touches
absdatabase.sqlite: everything goes through the Audiobookshelf API and the library folder.
The settings page lives in the web client and reaches this service through a proxy route.
"""
import base64
import glob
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
from addons import Addons  # noqa: E402
from catalog import BadCatalog, Catalog, is_text  # noqa: E402
from covers import COVER_TABLES, Covers  # noqa: E402
from own import OWN_TABLES, Own  # noqa: E402
from personal import TABLES, WORKER, Personal  # noqa: E402
from recs import NEWS_TABLE, Recs  # noqa: E402
from home import HOME, Home  # noqa: E402
from intake import Intake  # noqa: E402
from jobs import Jobs  # noqa: E402
from pick import Pick  # noqa: E402
from people import PEOPLE_TABLE, People  # noqa: E402
from wishes import WISH_TABLES, Wishes  # noqa: E402
from stub import KIND, STUB, is_ours, voices, write_stub  # noqa: E402
from texts import AGAIN_IN, TEXT_TABLES, Texts  # noqa: E402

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
FIND_OWN = 60  # seconds to look for people with a link of our own, when there are others to try
MARK = '.free-library'
UA = {'User-Agent': f'abs-free-library/{VERSION}'}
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


def taken(folder):
    """Bytes on the disk. A file that has not come whole is sparse."""
    return sum(os.lstat(os.path.join(d, f)).st_blocks * 512 for d, _, files in os.walk(folder) for f in files)


def outside(path):
    """In a container: does the folder lie on a disk of the host? What is written beside goes away together with the container."""
    path, best = os.path.realpath(path), '/'
    try:
        for line in open('/proc/self/mountinfo', encoding='utf-8'):
            at = re.sub(r'\\(\d{3})', lambda m: chr(int(m[1], 8)), line.split()[4])
            if (path + '/').startswith(at.rstrip('/') + '/') and len(at) > len(best):
                best = at
    except OSError:
        return True
    return best != '/'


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
        self.clients = os.environ.get('FL_CLIENTS', '')
        self.addons = os.environ.get('FL_ADDONS', '/opt/abs-free-library-addons')
        # for tests on one machine
        self.p2p_peers = [x.rsplit(':', 1) for x in os.environ.get('FL_P2P_PEERS', '').split()]
        self.p2p_trackers = os.environ.get('FL_P2P_TRACKERS', '').split()
        self.p2p_address = os.environ.get('FL_P2P_ADDRESS', '')
        self.p2p_port = int(os.environ.get('FL_P2P_PORT') or 0)  # in a container it has to be known beforehand
        self.box = bool(os.environ.get('FL_CONTROL'))  # in a container, see docker/
        self.dht = [(a, int(p)) for a, p in (x.rsplit(':', 1) for x in os.environ.get('FL_DHT', '').split())]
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
    'source': {'kind': 'url', 'url': '', 'file': None, 'etag': None, 'seq': 0, 'auto_new': True, 'every': 1, 'checked': None, 'error': None},
    'path': '', 'db_home': None,
    'library': {'name': '', 'icon': 'headphones', 'square': True, 'hide_single': False, 'later_only': False, 'percent': 95},
    'library_id': None, 'sel': None, 'placed': False,  # placed: it has been put first in the list, once; after that people arrange it as they like
    'download': {'all': False, 'fresh': False, 'listen': True, 'space': True, 'min_free_gb': 20, 'texts': False, 'night': True, 'night_hour': 4},
    'wish_ran': None,  # the day and the hour of the last night the lists were sent for
    'p2p': {'port': 0, 'up_mb': 0, 'down_mb': 0, 'dht': False, 'interface': '', 'proxy_host': '', 'proxy_port': 1080, 'proxy_user': '', 'proxy_password': '', 'at_once': 50},
    'extras': {'ratings': True, 'community': True, 'own': True, 'stops': True, 'stops_own': True, 'stops_common': True, 'recs': True},  # stops: at least one of the two
    'one_card': True,  # a book with several recordings stands on the shelves once
    'own_next': -1,  # the next free number for them, counted down
    'own_seen': '',  # books that people have put into the folder themselves, as of the last scan
    'nested_series': True,  # a series that is part of another one stands inside it
    'key_id': None, 'work_key': None, 'made_keys': None, 'stop_tags': {},
    'want': None,  # the catalog that is being loaded: {url, kind, apply, paused}
    'bad_base': None,  # the version that came and could not be used
    'base_was': None,  # the catalog that was deleted with a button of 0.19: if the same one comes back, ratings and stop lists fit it
    'last_base': None,  # how the last one came: {seconds, got, reused, at}
    'unfinished': [],  # books whose files are being changed right now or could not be, see settle()
    'adult_marked': False,  # books for adults got their mark, which versions before 0.18 did not write
    'todo': [], 'plan': None, 'dropped': False, 'ran': None,  # long jobs that are not finished yet, see jobs.py
    'paused': False,  # nothing is downloaded until somebody says so
    'lang': None,  # of Audiobookshelf, as it was last seen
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
              uploaded integer not null default 0, stop text not null default '[]', asked_by text, night integer not null default 0,
              tries integer not null default 0, again_at integer);  -- what did not come is asked for again at this time
            create table if not exists files (item integer, n integer, name text, title text, sec real, size integer, primary key (item, n));
        ''' + TABLES + OWN_TABLES + TEXT_TABLES + COVER_TABLES + NEWS_TABLE + WISH_TABLES + PEOPLE_TABLE + 'create table if not exists links (hash text primary key, uploaded integer not null default 0);')
        have = {r['name'] for r in self.q('pragma table_info(items)')}
        for name, kind in {'meta': 'text', 'uploaded': 'integer not null default 0', 'stop': "text not null default '[]'", 'asked_by': 'text', 'night': 'integer not null default 0', 'tries': 'integer not null default 0', 'again_at': 'integer'}.items():  # made by an earlier version
            if name not in have:
                self.q(f'alter table items add column {name} {kind}')
        have = {r['name'] for r in self.q('pragma table_info(texts)')}
        for name, kind in {'tries': 'integer not null default 0', 'again_at': 'integer'}.items():
            if name not in have:
                self.q(f'alter table texts add column {name} {kind}')
        if 'src' not in {r['name'] for r in self.q('pragma table_info(covers)')}:
            self.q('alter table covers add column src text')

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


# ---------- the module ----------
class Module(Personal, Own, Texts, Covers, Addons, Recs, Wishes, Intake, Home, Jobs, People, Pick):
    Fail, UA, VERSION = Fail, UA, VERSION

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
        self.space, self.speed_lock = threading.RLock(), threading.Lock()
        self.turn = threading.Lock()  # of those who want to begin a job
        self.jobs, self.busy = queue.Queue(), threading.Lock()  # busy: one change of the library folder at a time
        self.low_space, self.library_missing, self.stopping = None, False, False
        self.paused = self.st.get('paused')
        self.wake, self.due = threading.Event(), threading.Event()
        self.texts_due, self.blocked, self.applying = set(), set(), False
        self.p2p, self.p2p_error, self.counted, self.next_byte = None, None, {}, 0
        self.covers_seen = None, 0
        self.counting, self.settle_at, self.settler = threading.Lock(), 0, None
        self.texts_start()
        self.addons, self.addons_broken, self.tried = {}, {}, {}
        self.st.q("update items set error=null where error like 'archive%'")  # of the versions that downloaded from a site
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
            if not lang:
                lang = self.abs.status().get('language') or 'en'
                if lang != self.st.get('lang'):
                    self.st.set('lang', lang)
        except OSError:
            lang = self.st.get('lang') or 'en'  # it is being restarted
        return self.locales.get(lang.lower()) or self.locales.get(lang.split('-')[0].lower()) or self.locales['en']

    def start(self):
        self.clear_aside()
        self.covers_old()
        self.start_p2p()
        self.home_settle()
        self.addons_start()
        self.base_resume()
        self.job_resume()
        self.people_start()
        for f in (self.job_loop, self.download_loop, self.tick_loop, self.share_loop, self.personal_loop, self.texts_loop, self.people_loop):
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
            lang = (self.st.get('lang') or 'en').split('-')[0].lower()
        dl = self.st.get('download')
        return f"{lang if lang in voices() else 'en'}-{'wait' if dl['all'] or dl['listen'] else 'ask'}"

    def refresh_stubs(self, voice):
        """Another language or another way of downloading, or stand-ins an older version of the module has made"""
        rows, new = self.st.q("select id,abs_id from items where state='stub' and gone=0"), []
        for n, r in enumerate(rows):
            self.step('voices', n, len(rows))
            with self.busy:
                if r['id'] not in self.loading and os.path.isdir(self.dir(r['id'])) and not is_ours(os.path.join(self.dir(r['id']), STUB), voice, self.stub_length(r['id'])) and self.st.q('select state from items where id=?', r['id']) == [{'state': 'stub'}]:
                    self.put_stub(r['id'], voice)
                    new.append(r['abs_id'])
        if len(new) > 300 or None in new:
            with self.busy:
                self.scan(len(self.st.q('select id from items')))
        else:  # a few: no need to go through the whole library
            for x in new:
                try:
                    self.patient('POST', f'/api/items/{x}/scan', timeout=600)
                except urllib.error.HTTPError as e:
                    if e.code != 404:
                        raise
        self.st.set('stub_voice', f'{voice} {KIND}')

    def stub_length(self, i):
        known = self.st.q('select sum(sec) s from files where item=?', i)[0]['s']
        return known or (self.cat.editions.get(i) or {}).get('seconds') or 60

    def put_stub(self, i, voice=None):
        if self.only_text(i):
            return self.put_note(i)
        path = os.path.join(self.dir(i), STUB)
        write_stub(path + '.tmp', self.stub_length(i), voice or self.stub_voice())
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

    def wipe(self, keep_base=False):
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
        if not keep_base:
            self.home_erase(os.path.join(path, HOME))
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
                self.wipe(keep_base=again)
                self.st.q('delete from items')
                self.st.q('delete from files')
                self.st.set('unfinished', [])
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
                if not os.path.exists(os.path.join(path, MARK)) and set(os.listdir(path)) - {HOME}:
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
        if self.cfg.box and not outside(path):
            raise Fail('folder_inside')
        return path

    def set_folder(self, path):
        path = self.free_folder(path)
        try:
            fresh = not os.path.isdir(path)
            os.makedirs(path, exist_ok=True)
            if not fresh and not os.path.exists(os.path.join(path, MARK)) and set(os.listdir(path)) - {HOME}:
                raise Fail('folder_not_empty')
            os.makedirs(os.path.join(path, MARK), exist_ok=True)
        except OSError as x:
            raise Fail('folder_not_writable') from x
        self.st.set('path', path)
        self.home_settle()

    def other_base(self):
        """The numbers of the next catalog mean other books and people. What was said about the former ones goes, except about books of one's own: theirs are below zero."""
        for r in self.st.q('select id from items'):
            self.unshare(r['id'])
        for t in ('items', 'files', 'news', 'texts'):
            self.st.q(f'delete from {t}')
        for t, c in (('ratings', 'id'), ('stops', 'id'), ('mains', 'book'), ('wish_items', 'item')):
            self.st.q(f'delete from {t} where {c}>0')
        self.st.set('sel', None)

    def take(self, cat, new, etag=None):
        """A checked catalog, new: its file. Use it at once or keep it until confirmed."""
        self.step('check')
        if self.cat and self.st.get('library_id') and self.library_there():
            if cat.meta['source_id'] != self.cat.meta['source_id']:
                raise Fail('other_source', name=cat.meta.get('name') or cat.meta['source_id'])
            diff = self.diff(cat)
            if any(diff[k] for k in ('fresh', 'changed', 'gone')):
                self.pending = dict(cat=cat, etag=etag, version=cat.meta['version'], **diff)
                return
        was = self.cat.meta['source_id'] if self.cat else self.st.get('base_was')
        if was and was != cat.meta['source_id']:
            self.other_base()
        self.st.set('base_was', None)
        self.adopt(cat, new, etag)
        if self.st.get('library_id'):
            with self.busy:
                if self.covers_place():
                    self.scan(len(self.st.q('select id from items')))

    def library_there(self):
        try:
            return self.find_library()
        except (Fail, OSError):
            return True

    def adopt(self, cat, path, etag):
        os.replace(path, self.file('catalog.sqlite'))
        self.covers_take()
        self.cat, self.pending, self.tried, self.text_tried, self.text_dead = cat, None, {}, {}, {}  # the links may be new
        self.use_trackers()
        self.st.merge('source', etag=etag)

    def diff(self, cat):
        old, new = self.cat.editions, cat.editions
        fresh = [i for i in new if i not in old]
        want = set(cat.wanted(self.st.get('sel'))) if self.st.get('sel') else set()
        return dict(fresh=fresh, take=[i for i in fresh if i in want and self.obtainable(i, cat)], gone=[i for i in old if i not in new],
                    changed=[i for i in new if i in old and cat.fingerprint(new[i]) != self.cat.fingerprint(old[i])])

    def doubtful(self):
        """The waiting version has lost a good part of the books: more likely a mistake of whoever made it. It is not taken into use by itself."""
        gone = len(self.pending['gone']) if self.pending else 0
        return gone >= 20 and gone > .3 * len(self.cat.editions)

    def check_source(self, apply=None):
        src = self.st.get('source')
        if src['kind'] != 'url' or not src['url']:
            raise Fail('no_link')
        self.base_start(src['url'], apply, by_hand=apply is None)

    def apply_update(self):
        """The new version is taken into use at once. What follows from it for the library is written down first: it may take long."""
        p = self.pending
        if not p:
            raise Fail('nothing_to_update')
        have, old = {r['id'] for r in self.st.q('select id from items')}, self.cat.editions
        self.st.set('plan', dict(version=p['version'], etag=p['etag'], **{k: p[k] for k in ('changed', 'fresh', 'gone', 'take')},
                                 before=[i for i in old if self.obtainable(i, here=())], owned=sorted({old[i]['book']['id'] for i in have if i in old}),
                                 was={i: [old[i]['text']['id'], old[i]['kind']] for i in p['gone'] if i in have and old[i].get('text')}))
        self.job_add('finish_update')
        self.adopt(p['cat'], self.file('incoming/ready/catalog.sqlite'), p['etag'])

    def finish_update(self):
        """The library after a new version of the catalog. Every step may be done twice: this begins anew when it was broken off."""
        p = self.st.get('plan')
        if not p or not self.cat or self.cat.meta['version'] != p['version'] or self.pending and self.pending['etag'] == p['etag']:
            return  # broken off before the version was taken into use: it still waits, see tick_loop()
        ready = self.file('incoming/ready')
        if os.path.isdir(ready) and not self.pending:
            self.covers_take()
        have = {r['id']: r for r in self.st.q('select * from items')}
        before, gone, fresh = set(p['before']), set(p['gone']), set(p['fresh'])
        dl = self.st.get('download')
        now = int(time.time())  # the links may be right now
        self.st.q("delete from texts where state='failed' and again_at is null")
        self.st.q("update texts set again_at=? where state='failed'", now)
        self.st.q('update items set again_at=? where again_at is not null', now)
        with self.busy:
            tr = self.tr()
            for n, i in enumerate(p['changed']):
                if i in have:
                    self.step('texts', n, len(p['changed']))
                    self.write_meta(i, tr)
            heard = self.progress() if any(i in have for i in gone) else {}
            drop = [i for i in gone if i in have and have[i]['state'] != 'audio' and not self.st.q("select 1 from texts where item=? and state='here'", i) and not heard.get(have[i]['abs_id'])]
            for i in gone:  # downloaded or started books stay, only marked
                self.st.q('update items set gone=1 where id=?', i)
            for i in fresh:
                self.st.q('update items set gone=0 where id=?', i)
            take = p['take']
            if self.st.get('sel'):  # a link has appeared: the book comes into the library; there is none: nobody is shown what cannot be had
                have = {r['id']: r for r in self.st.q('select * from items')}
                here = self.here()
                take = [i for i in self.wanted(self.st.get('sel')) if i in fresh or i not in have and i not in before]  # what was deleted in Audiobookshelf stays deleted
                away = [i for i in have if i in self.cat.editions and not self.obtainable(i, here=here)]
                if away:
                    heard = heard or self.progress()
                    drop += [i for i in away if not heard.get(have[i]['abs_id'])]
            for i, n in self.heirs({int(k): v for k, v in p['was'].items()}, set(take) - set(have)).items():
                self.pass_on(i, n, tr, self.stub_voice())
                drop = [x for x in drop if x != i]
            self.note_news(set(p['owned']), {*fresh, *take})
            changed = self.covers_place()
            self.sync(take, drop, auto=dl['all'] and dl['fresh'], scan=bool(p['changed']) or changed)
        self.st.set('plan', None)
        self.text_wake.set()
        log.info('catalog %s: new %d (added %d), changed %d, gone %d', p['version'], len(fresh), len(p['take']), len(p['changed']), len(gone))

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
            audiobooksOnly=False, coverAspectRatio=1 if x['square'] else 0, hideSingleBookSeries=x['hide_single'],
            onlyShowLaterBooksInContinueSeries=x['later_only'], markAsFinishedPercentComplete=x['percent'], markAsFinishedTimeRemaining=None,
            metadataPrecedence=['absMetadata'], disableWatcher=True, autoScanCronExpression=None, epubsAllowScriptedContent=False,
            skipMatchingMediaWithAsin=False, skipMatchingMediaWithIsbn=False))

    def set_choice(self, sel):
        if not self.cat:
            raise Fail('no_catalog')
        sel = self.cat.remember(dict(genres=[int(x) for x in sel['genres']], subs=[int(x) for x in sel['subs']], langs=[str(x) for x in sel['langs']],
                                     authors_off=[int(x) for x in sel['authors_off']], books_off=[int(x) for x in sel['books_off']]))
        return sel, self.wanted(sel)

    def obtainable(self, i, cat=None, here=None):
        """Is there a link to it, or is it here already?"""
        e = (cat or self.cat).editions[i]
        return bool(e['magnets'] if e['kind'] == 'audio' else self.text_ways(e)) or i in (self.here() if here is None else here)

    def here(self):
        return {r['i'] for r in self.st.q("select id i from items where state='audio' union select item from texts where state='here'")}

    def shown(self):
        """A test: may this recording stand in the library? One that cannot be had does not come into it; one that is there does not go because of that."""
        have = {r['id'] for r in self.st.q('select id from items where gone=0')}
        return lambda i: i in have or self.obtainable(i, here=())

    def wanted(self, sel):
        return list(filter(self.shown(), self.cat.wanted(sel)))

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
        sel = self.st.get('sel') or self.cat.everything()
        want = set(self.wanted(sel))
        if not want:
            raise Fail('no_links' if self.cat.wanted(sel) else 'nothing_chosen')
        with self.busy:
            self.find_library()
            have = {r['id'] for r in self.st.q('select id from items where gone=0')}
            have = {i for i in have if i not in want or os.path.isdir(self.dir(i))}  # folders removed by hand are made again
            half = {r['id'] for r in self.st.q('select id from items where abs_id is null')} & want  # broken off in the middle: looked through again
            self.sync(sorted(want - have | half), sorted(have - want), auto=True, scan=True)
        self.did(5)

    def library_first(self):
        """Our library stands first in the list of Audiobookshelf. Done once: whoever moves it later has the last word."""
        lib = self.st.get('library_id')
        if not lib or self.st.get('placed'):
            return
        try:
            every = [x['id'] for x in self.api('GET', '/api/libraries')['libraries']]
            if lib not in every:
                return
            if every[0] != lib:
                self.api('POST', '/api/libraries/order', [dict(id=x, newOrder=n) for n, x in enumerate([lib, *(x for x in every if x != lib)], 1)])
            self.st.set('placed', True)
        except (Fail, OSError) as x:  # not a reason to stop; the watch comes back to it
            log.warning('the library could not be put first: %s', x)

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

    def card_whole(self, i, row):
        """Is the folder of a book complete? It is not when the making of it was broken off."""
        d = self.dir(i)
        if row['abs_id']:
            return os.path.isdir(d)
        return os.path.isfile(os.path.join(d, 'metadata.json')) and any(os.path.isfile(os.path.join(d, n)) for n in (STUB, 'book.epub'))

    def sync(self, add, remove, auto, scan=False):
        self.patient('GET', '/status')  # its language is needed for every card: not before it answers
        tr, path, voice = self.tr(), self.st.get('path'), self.stub_voice()
        if not self.st.q('select id from items limit 1'):
            self.st.set('stub_voice', f'{voice} {KIND}')
        if not self.st.get('library').get('name'):
            self.st.merge('library', name=tr['library_name'])
        rows, stop, left = {r['id']: r for r in self.st.q('select * from items')}, self.stop_map(), []
        for n, i in enumerate(remove):
            self.step('remove', n, len(remove))
            self.unshare(i)
            if rows[i]['abs_id']:
                try:
                    self.patient('DELETE', f"/api/items/{rows[i]['abs_id']}?hard=1")
                except urllib.error.HTTPError as x:
                    if x.code != 404:
                        raise
            shutil.rmtree(self.dir(i), ignore_errors=True)
            self.st.q('delete from files where item=?', i)
            self.st.q('delete from items where id=?', i)
        self.cards_room([i for i in add if i not in rows or i in remove or not self.card_whole(i, rows[i])])
        for n, i in enumerate(add):
            self.step('stubs', n, len(add))
            if i in rows and i not in remove and self.card_whole(i, rows[i]):
                self.st.q('update items set gone=0 where id=?', i)
                continue
            if self.stopping:
                raise InterruptedError
            os.makedirs(self.dir(i), exist_ok=True)
            self.st.q('insert or replace into items (id,state,auto,stop) values (?,?,?,?)', i, 'text' if self.only_text(i) else 'stub', int(bool(auto)), stop.get(i, '[]'))
            try:
                self.write_meta(i, tr)
                self.cover_place(i)
                self.put_stub(i, voice)
            except OSError:  # the disk: the next one would end the same way
                raise
            except Exception:  # something odd about this one book. The others need not wait for it
                log.exception('%s cannot be made, left out', i)
                left.append(i)
                shutil.rmtree(self.dir(i), ignore_errors=True)
                self.st.q('delete from items where id=?', i)
                if len(left) > 50:  # it is not about a book
                    raise
        if left:
            log.warning('%d books are left out: %s', len(left), left)
        if not self.st.get('library_id'):
            self.step('library')
            self.st.set('library_id', self.api('POST', '/api/libraries', {**self.library_body(), 'mediaType': 'book', 'folders': [{'fullPath': path}]})['id'])
            self.library_missing = False
            self.st.set('placed', False)
            self.library_first()
            scan = True
        elif any(self.only_text(i) for i in add):
            self.take_texts()
        if add or scan:
            self.scan(len(self.st.q('select id from items')))
        self.wake.set()
        self.due.set()

    # ---------- jobs ----------
    def step(self, stage, done=0, total=0):
        if self.job and threading.current_thread().name in ('job_loop', 'base'):
            self.job.update(stage=stage, done=done, total=total)

    # ---------- downloads ----------
    def waiting(self):
        """Books to download, in order: first those somebody pressed Play on, then those of the lists of wishes, sent for at night."""
        dl = self.st.get('download')
        return [r['id'] for r in self.st.q(
            "select id,asked from items where state='stub' and gone=0 and abs_id is not null and (asked is not null or again_at<=? or (? and auto=1 and evicted=0 and "
            "(error is null or error='low_space' or error_at<?))) order by asked is null, night, asked, error is not null, id", int(time.time()), int(dl['all']), int(time.time()) - 6 * 3600)
                if r['asked'] or (self.cat.editions.get(r['id']) or {}).get('magnets')]  # without a link there is nowhere to take it from

    def download_loop(self):
        while True:
            self.wake.wait(30)
            self.wake.clear()
            if self.stopping:
                return
            try:
                if self.cat and self.supported() and time.time() >= self.hold and not self.paused:
                    self.fill()
            except Exception:
                log.exception('download loop')
                time.sleep(30)

    def quit(self):
        """Should this download stop: the module does, all of them are paused, or somebody pressed Cancel"""
        return self.stopping or self.paused or bool(self.mine.now['cancel'])

    def torrents_of(self, i):
        return {h.upper() for m in self.cat.editions[i]['magnets'] for h in re.findall(r'btih:(\w+)', m['link'])}

    def own_torrent(self, i, text=False):
        """One edition, one link: the sound of a recording, or the text of the book that lies beside it. Plain names, nothing else inside,
        so whoever has the same files gets the same hash. What every server makes for itself is left out: metadata.json, the cover,
        the stand-in. Returns (hash, torrent, files). Call it with `busy` held."""
        from p2p import info_hash, lt, make_torrent
        files = self.text_files(i) if text else self.sound_files(i)
        if not files:
            raise Fail('internal')
        name = str(self.cat.editions[i]['text']['id'] if text else i)
        torrent = make_torrent(None, name, [(f['name'], f['size']) for f in files], at=self.dir(i))
        return info_hash(lt.torrent_info(lt.bdecode(torrent))), torrent, files

    def sound_files(self, i):
        return self.st.q("select f.name,f.title,f.sec,f.size from files f join items i on i.id=f.item where i.id=? and i.state='audio' order by f.n", i)

    def text_files(self, i):
        row = self.text_row(i)
        return [dict(name=row['name'], title=None, sec=None, size=row['size'])] if row and row['state'] == 'here' and self.cat.editions[i]['text'] else []

    def own_link(self, i, only=None, text=False):
        """Share it. only: when the hash is one of these. Returns (hash, files)."""
        with self.busy:
            h, torrent, files = self.own_torrent(i, text)
            if only is None or h in only:
                self.p2p.library = self.st.get('path')
                self.p2p.add(i, torrent, {n: f"{self.rel(i)}/{f['name']}" for n, f in enumerate(files)})
            return h, files

    def better(self):
        """The keeper of the catalog has put the files of a book in order, and an earlier copy is here already. The same files are only
        shared under the new link too; of others what differs is downloaded, aside, and the book is changed in one go. One at a time.
        On the keeper's own server the folder is the pattern, not the link."""
        if self.keeper():
            return
        self.better_texts()
        now = time.time()
        for r in self.st.q("select id,abs_id from items where state='audio' and id>0 order by id") if self.cat and self.supported() else []:
            i, e = r['id'], self.cat.editions.get(r['id'])
            links = {h.upper() for m in (e or {}).get('magnets', []) if m['own'] for h in re.findall(r'btih:(\w+)', m['link'])}
            if not links or links & self.p2p.of(i) or self.tried.get(i, 0) > now or i in self.loading:
                continue
            self.tried[i] = now + 6 * 3600
            h, files = self.own_link(i, links)
            if h in links:
                log.info('%s: the files are the same, shared under the new link', i)
                continue
            if r['abs_id'] in self.open_books():
                self.tried[i] = now + 900
                continue
            if self.free() < self.floor() + sum(f['size'] for f in files) * 1.05 + self.cat.size(e) * 1.02:
                continue
            if self.torrents_of(i) & self.text_busy():
                self.tried[i] = now + 60
                continue
            self.loading[i] = dict(id=i, title=e['book']['title'], done=0, total=self.cat.size(e), speed=0, peers=0, source=None, room=False, cancel=False)
            threading.Thread(target=self.improve, args=(i, e, files), daemon=True, name=f'better-{i}').start()
            return

    def open_books(self):
        return {s.get('libraryItemId') for s in self.api('GET', '/api/sessions/open')['sessions']}

    def improve(self, i, e, files):
        self.mine.now = self.loading[i]
        try:
            log.info('%s %s: files put in order, %s', i, e['book']['title'], self.obtain(i, e, files))
        except InterruptedError:
            self.tried[i] = time.time() + 900
        except (Fail, OSError, http.client.HTTPException) as x:  # the book stays as it was
            log.info('%s: not yet by the new link: %s', i, x)
        except Exception:
            log.exception('%s', i)
        finally:
            shutil.rmtree(os.path.join(self.st.get('path'), MARK, str(i)), ignore_errors=True)
            self.loading.pop(i, None)
            if i in self.unfinished():
                self.settle_at = 0
            self.wake.set()

    def fill(self):
        """Start as many downloads as allowed."""
        limit = 1 if self.low_space else self.st.get('p2p')['at_once']  # while there is no room, one book is enough to ask
        taken = self.text_busy().union(*(self.torrents_of(i) for i in list(self.loading) if i in self.cat.editions))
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
            self.loading[i] = dict(id=i, title=e['book']['title'], done=0, total=self.cat.size(e), speed=0, peers=0, source=None, room=False, cancel=False)
            threading.Thread(target=self.download, args=(i, e), daemon=True, name=f'load-{i}').start()

    def download(self, i, e):
        self.mine.now = self.loading[i]
        keep = False  # what has come so far, for the next attempt
        try:
            how = self.obtain(i, e)
            self.st.q("update items set state='audio',asked=null,evicted=0,error=null,tries=0,again_at=null,got_at=? where id=?", int(time.time()), i)
            log.info('%s %s: %s', i, e['book']['title'], how)
        except Fail as x:
            if x.code == 'low_space':
                self.low_space, keep = x.params, True
                self.hold = time.time() + 30
                # the one who asked is told why; the turn of a book that comes by itself is not lost
                self.st.q("update items set error='low_space',error_at=? where id=? and asked is not null", int(time.time()), i)
                self.failed(i, 'low_space', once=False)
                return
            log.warning('%s %s: %s', i, e['book']['title'], x)
            keep = x.code == 'nobody_shares'
            self.failed(i, x.code)
        except InterruptedError:
            keep = (self.stopping or self.paused) and not self.current['cancel']
        except (urllib.error.URLError, ConnectionError, TimeoutError, http.client.HTTPException) as x:
            if isinstance(x, urllib.error.HTTPError):
                log.exception('%s', i)
                self.failed(i, 'internal')
                return
            # Audiobookshelf is being restarted. The book stays in the queue; if its files are in the folder already, settle() finishes the work
            log.info('%s: Audiobookshelf is not answering (%s)', i, x)
            self.hold = max(self.hold, time.time() + 15)
            if i in self.unfinished():
                self.st.q('update items set asked=null where id=?', i)
            else:
                keep = True
        except Exception:
            log.exception('%s', i)
            self.failed(i, 'internal')
        finally:
            if self.st.get('path') and not keep:
                shutil.rmtree(os.path.join(self.st.get('path'), MARK, str(i)), ignore_errors=True)
            self.loading.pop(i, None)
            if i in self.unfinished():
                self.settle_at = 0
            self.wake.set()

    def failed(self, i, code, once=True):
        """It did not come. What a person asked for is tried again by itself: soon, then less and less often, for two weeks.
        A book of the night waits for the next night; where there is no link, waiting does not help."""
        now = int(time.time())
        r = next(iter(self.st.q('select asked,again_at,tries,night from items where id=?', i)), None)
        if not r:
            return
        again = None
        if (r['asked'] or r['again_at']) and not r['night'] and code not in ('no_source', 'no_libtorrent', 'folder_not_writable') and r['tries'] < len(AGAIN_IN) + 10:
            again = now + AGAIN_IN[min(r['tries'], len(AGAIN_IN) - 1)]
        self.st.q('update items set asked=null,again_at=?,tries=tries+1' + (',error=?,error_at=?' if once else '') + ' where id=?', again, *((code, now) if once else ()), i)

    def pause(self, on):
        """All the downloads at once. What has come so far stays; sharing goes on."""
        self.paused = self.st.set('paused', bool(on))
        self.wake.set()
        self.text_wake.set()

    def ready(self, i):
        """Is there a place for the audio? Asked before anything is downloaded: the disk may be not mounted, the folder deleted by hand,
        the card deleted in Audiobookshelf. Without this the book was downloaded, found no place and was downloaded again, without end."""
        if not os.path.isdir(os.path.join(self.st.get('path'), MARK)):
            raise Fail('folder_not_writable')
        with self.busy:
            row = self.st.q('select abs_id from items where id=?', i)
            if not row:
                raise InterruptedError
            try:
                self.api('GET', f"/api/items/{row[0]['abs_id']}")
            except urllib.error.HTTPError as x:
                if x.code != 404:
                    raise
                if not os.path.isdir(self.dir(i)):
                    self.forget(i)
                    raise InterruptedError from x
                self.settle_at = 0
                raise Fail('scan_incomplete', n=1) from x
            if not os.path.isdir(self.dir(i)):
                os.makedirs(self.dir(i))
                self.write_meta(i, self.tr())
                self.put_stub(i)

    def obtain(self, i, e, old=None):
        """old: files that are here already, to take from them what is the same"""
        self.ready(i)
        tmp = os.path.join(self.st.get('path'), MARK, str(i))
        os.makedirs(tmp, exist_ok=True)  # an interrupted download may have left something there
        files, shares, how = self.from_magnets(i, e, tmp, old and [os.path.join(self.dir(i), f['name']) for f in old])
        text = next((f for f in files if f['sec'] is None and is_text(f['name'])), None)
        files = [f for f in files if f is not text]
        with self.busy:
            d = self.dir(i)
            row = self.st.q('select abs_id from items where id=?', i)
            if self.quit() or not row or not os.path.isdir(d):  # cancelled, or removed from the choice meanwhile
                raise InterruptedError
            if old and row[0]['abs_id'] in self.open_books():
                raise InterruptedError
            self.begin(i)
            if old:
                self.p2p.keep(i, self.text_path(i))
                self.aside(i, [f['name'] for f in old])
            for f in files:
                os.replace(f.pop('path'), os.path.join(d, f['name']))
            if text:  # a public torrent had the text as well
                self.text_unshare(i)
                self.aside(i, [n for n in os.listdir(d) if re.fullmatch(r'book\.\w+', n)])
                os.replace(text['path'], os.path.join(d, text['name']))
                self.st.q("insert or replace into texts (item,state,name,size) values (?,'here',?,?)", i, text['name'], text['size'])
            self.st.q('delete from files where item=?', i)
            for n, f in enumerate(files):
                self.st.q('insert into files values (?,?,?,?,?,?)', i, n, f['name'], f['title'], f['sec'], f['size'])
            if os.path.exists(os.path.join(d, STUB)):
                os.replace(os.path.join(d, STUB), os.path.join(tmp, STUB))  # deleted after the scan, see aside()
            for torrent, numbers, edges in shares:
                self.p2p.library = self.st.get('path')
                self.p2p.add(i, torrent, numbers, edges)
            self.write_meta(i, self.tr())
            try:
                if text:
                    self.scan_text(i, row[0]['abs_id'])
            except Fail:  # Audiobookshelf does not take the text; the sound is no worse for it
                text = None
            if not text:
                self.api('POST', f"/api/items/{row[0]['abs_id']}/scan", timeout=600)
            self.st.q("update items set state='audio' where id=?", i)
            self.finish(i)
            shutil.rmtree(self.aside(i), ignore_errors=True)
        return how

    # ---------- p2p ----------
    def p2p_settings(self):
        x = self.st.get('p2p')
        if not x['port']:  # the well-known 6881-6889 are the first to be blocked
            x = self.st.set('p2p', dict(x, port=self.cfg.p2p_port or random.randint(20000, 60000)))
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
            self.base_share()
        except ImportError:
            self.p2p_error = 'no_libtorrent'
            log.warning('libtorrent is not installed: no downloads, no sharing')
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
                if self.p2p and self.cat and self.st.get('path'):
                    for r in self.st.q("select id from items where state='audio' or id in (select item from texts where state='here') order by id"):
                        if self.stopping:
                            return
                        if r['id'] not in self.loading and r['id'] in self.cat.editions:
                            try:
                                self.share(r['id'])
                            except OSError as x:  # the others are shared all the same
                                log.warning('%s: not shared: %s', r['id'], x)
                                self.settle_at = min(self.settle_at, time.time() + 300)
                    if not self.paused:
                        self.better()
                    self.count_uploads()
                    self.p2p.ask()
            except Exception:
                log.exception('share')
            time.sleep(20)

    def share(self, i):
        for text, files in ((False, self.sound_files(i)), (True, self.text_files(i))):
            if files and f"{self.rel(i)}/{files[0]['name']}" not in self.p2p.paths():
                self.own_link(i, text=text)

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
            for h, r in self.p2p.people.items():
                new = r['uploaded'] - self.counted.get(h, 0)
                if new > 0:
                    self.st.q('insert into links (hash,uploaded) values (?,?) on conflict (hash) do update set uploaded=uploaded+excluded.uploaded', h, new)
                self.counted[h] = r['uploaded']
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
        loading = [dict(about(i), state='loading', **self.now(c)) for i, c in sorted(self.loading.items())]
        waiting = [i for i in self.waiting() if i not in self.loading]
        shared = [dict(about(i), total=items[i]['uploaded'], **{k: r[k] for k in ('state', 'up', 'peers')}) for i, r in rows.items() if i in items]
        shared += [dict(about(i), total=items[i]['uploaded'], state='preparing', up=0, peers=0) for i in items if i not in rows] if self.p2p else []
        shared.sort(key=lambda r: (-r['up'], -r['peers'], -r['total'], r['title']))
        failed = [dict(about(r['id']), state='failed', error=r['error'], again=r['again_at']) for r in self.st.q("select id,error,again_at from items where state='stub' and error is not null and error<>'low_space' order by error_at desc limit 200")]
        now, texts, text_failed = self.texts_moving()
        loading, failed = loading + now, failed + text_failed
        return dict(paused=self.paused, settings=settings, has_password=bool(x['proxy_password']), interfaces=self.interfaces(), vpn=vpn, error=self.p2p_error, total=total,
                    uploaded=self.st.get('uploaded'), down=sum(c['speed'] for c in loading), loading=loading,
                    queued=([x for x in texts if x['item']] + [dict(about(i), state='queued', size=size(i)) for i in waiting] + [x for x in texts if not x['item']])[:200],
                    queued_count=len(waiting) + len(texts), queued_size=sum(size(i) for i in waiting) + sum(x['size'] for x in texts),
                    failed=failed, shared=shared[:200], shared_count=len(shared))

    @staticmethod
    def now(c):
        left = max(0, c['total'] - c['done'])
        return dict({k: c[k] for k in ('done', 'total', 'source', 'peers')}, speed=round(c['speed'] or 0), left=left, eta=round(left / c['speed']) if c['speed'] else None)

    def from_magnets(self, i, e, tmp, old=None):
        """The links of the keeper of the catalog go first: their files are in order already. Then the public ones."""
        if not e['magnets']:
            raise Fail('no_source')
        if self.p2p is None:
            raise Fail('no_libtorrent')
        if not old:
            self.room(i, self.cat.size(e) - taken(tmp))
        from p2p import SOUND, NoFiles, NoPeers
        known = {f['name']: f['size'] for f in e['files']}
        own = [m for m in e['magnets'] if m['own']]
        public = [] if old else [m for m in e['magnets'] if not m['own']]
        whole = [[m] for m in own] + [[m] for m in public if m['part'] is None]
        parts = [m for m in public if m['part'] is not None]
        for group in whole + ([parts] if parts else []):
            ours = group[0]['own']
            want = None if ours or not known else known  # nothing is said of the files: everything there, or what the link names, is the book
            limit = None if ours or want else 3 * self.cat.size(e) + (1 << 26)
            got, shares, asked, complete = {}, [], [], False
            marks = [(re.findall(r'btih:(\w+)', m['link']) or ['x'])[0].upper()[:16] for m in group]
            folders = [f't{n}-{x}' for n, x in enumerate(marks)]

            def progress(d, speed, peers, total):
                if not want and not asked:
                    asked.append(1)
                    if not old and total > 1.05 * self.cat.size(e):  # the catalog did not know how big it is
                        self.room(i, total - taken(tmp))
                if d and len(asked) < 2:  # it goes: what has come by other links is not needed any more
                    asked[:] = [1, 1]
                    for x in glob.glob(os.path.join(glob.escape(tmp), 't*')):
                        if os.path.basename(x) not in folders:
                            shutil.rmtree(x, ignore_errors=True)
                self.current.update(done=have + d, speed=speed, peers=peers, source='p2p', **({} if want else {'total': have + total}))
            try:
                for n, m in enumerate(group):
                    have = sum(map(os.path.getsize, got.values()))
                    files, torrent, numbers, edges = self.p2p.fetch(
                        m['link'], want and {k: v for k, v in want.items() if k not in got}, os.path.join(tmp, folders[n]),
                        progress, self.quit, limit=limit, **({'find': FIND_OWN} if ours and len(e['magnets']) > 1 else {}), **({'old': old} if old else {}))
                    if not want and len(group) > 1:  # parts of one book may have files of the same name
                        files, numbers = {f'{n}/{k}': v for k, v in files.items()}, {f'{n}/{k}': v for k, v in numbers.items()}
                    got.update(files)
                    shares.append((torrent, numbers, edges))
                complete = True
            except InterruptedError:  # it is an OSError too: the module stops, or somebody pressed Cancel
                raise
            except NoPeers as x:  # the files stay: somebody may come later
                log.info('%s: %s: nobody (addresses %s, DHT nodes %s)', i, m['link'][:60], *(x.args if len(x.args) == 2 else ('?', '?')))
            except NoFiles as x:
                log.warning('%s: %s: %s', i, m['link'][:60], type(x).__name__)
                complete = True
            except OSError as x:
                log.warning('%s: torrent: %s', i, x)
                complete = True
            sound = [x for x in got if x.lower().endswith(SOUND)]
            if sound and (len(shares) == len(group) if not want else len(got) == len(want)):
                about = {f['name']: f for f in e['files']} if ours or want else {}
                order = [f['name'] for f in e['files']] if want else sound
                name = {x: own_name(n, x) for n, x in enumerate(order)}  # for everybody else the torrent stays as it was
                files = [dict(name=name[x], title=(about.get(os.path.basename(x)) or {}).get('title'), size=os.path.getsize(got[x]), path=got[x],
                              sec=(about.get(os.path.basename(x)) or {}).get('sec') or self.seconds(got[x])) for x in order]
                text = self.text_among({x: p for x, p in got.items() if x not in name}) if e['text'] and not self.text_files(i) else None
                if text:
                    if text[0]:
                        name[text[0]] = text[1]
                    files.append(dict(name=text[1], title=None, sec=None, size=os.path.getsize(text[2]), path=text[2]))
                shares = [(torrent, {k: f'{self.rel(i)}/{name[x]}' for x, k in numbers.items() if x in name}, edges) for torrent, numbers, edges in shares]
                return files, shares, 'our link' if ours else 'public link'
            for x in folders if complete else []:  # not the book
                shutil.rmtree(os.path.join(tmp, x), ignore_errors=True)
        raise Fail('nobody_shares')

    def slow_down(self, n):
        """The download limit also holds for texts, which come from sites."""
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
    def sounds(self, path, sec):
        """Is all the sound there? The length written in the file says nothing: half of a file still tells the whole. So it is read to the end."""
        exe = shutil.which('ffprobe') or os.path.join(self.cfg.abs_config, 'ffprobe')
        try:
            r = subprocess.run([exe, '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'packet=pts_time', '-of', 'csv=p=0', path], capture_output=True, text=True, timeout=600)
            last = float(r.stdout.rstrip().rsplit('\n', 1)[-1].split(',')[0])
        except (OSError, ValueError, subprocess.SubprocessError):
            return False
        return bool(sec) and abs(last - sec) <= max(2, .005 * sec)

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

    def cards_room(self, ids):
        """Books that are not downloaded take room too: a stand-in and a cover each. Tens of thousands of them are tens of gigabytes."""
        need = 0
        for i in ids:
            e = self.cat.editions[i]
            cover = next((c for c in map(self.cover_find, (e['cover'], e['book']['cover'])) if c), None)
            need += 20e3 + (cover[2] if cover else 0) + (0 if self.only_text(i) else 75e3 + 15 * (e['seconds'] or 60))  # see stub.py
        if need > 50e6 and self.free() < need + 1e9:
            raise Fail('cards_no_space', n=len(ids), need=round(need / 1e9, 1), free=round(self.free() / 1e9, 1))

    def room(self, i, need):
        """Make room for a download. Only finished books give way to it."""
        with self.space:
            others = sum(max(0, c['total'] - c['done']) for c in list(self.loading.values()) if c['room'] and c['id'] != i)  # promised to them
            target = self.floor() + max(0, need) * 1.02 + others
            if self.free() < target:
                self.clear_parts(everything=True)
            if self.free() < target and self.st.get('download')['space']:
                self.make_room(target, finished_only=True)
            if self.free() < target:
                raise Fail('low_space', need=round(need / 1e6), free=round(max(0, self.free() - others) / 1e6), reserve=round(self.floor() / 1e6))
            self.low_space = None
            self.current['room'] = True

    def make_room(self, target, finished_only=False):
        prog = self.progress()
        playing = {s.get('libraryItemId') for s in self.api('GET', '/api/sessions/open')['sessions']}
        done, untouched, wished = [], [], {r['item'] for r in self.st.q('select distinct item from wish_items')}
        for r in self.st.q("select * from items where state='audio' and abs_id is not null order by got_at"):
            ps = [p for p in prog.get(r['abs_id'], []) if p.get('isFinished') or (p.get('currentTime') or 0) > 0]
            if r['abs_id'] in playing:
                continue
            if not ps:
                untouched.append((r['got_at'] or 0, r))
            elif all(p.get('isFinished') for p in ps):
                done.append((max(p.get('finishedAt') or p.get('lastUpdate') or 0 for p in ps), r))
        queue_ = [r for _, r in sorted(done, key=lambda x: x[0])] + ([] if finished_only else [r for _, r in sorted(untouched, key=lambda x: x[0])])
        # what somebody wants to listen to goes last, and never for another book: it would be downloaded again the next night
        queue_ = [r for r in queue_ if r['id'] not in wished] + ([] if finished_only else [r for r in queue_ if r['id'] in wished])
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
        later = self.settle_at
        self.begin(i)
        if self.p2p:  # the text stays, and is shared as before
            self.count_uploads()
            self.p2p.keep(i, self.text_path(i))
        self.put_stub(i)
        try:
            self.aside(i, [f['name'] for f in self.st.q('select name from files where item=?', i)])
            self.st.q("update items set state='stub',evicted=1,asked=null where id=?", i)
            self.api('POST', f'/api/items/{abs_id}/scan', timeout=600)
        finally:
            shutil.rmtree(self.aside(i), ignore_errors=True)
            self.settle_at = 0  # taken back when all went well
        self.finish(i)
        self.settle_at = later

    # ---------- files and what Audiobookshelf knows of them ----------
    def aside(self, i, names=()):
        """Move files of a book out of its folder; they are deleted only after the scan. Audiobookshelf recognizes a file by its path
        and then by its inode number, and a disk gives the number of a deleted file to the next new one: metadata.json, written
        right after the stand-in was deleted, was taken for it, and the stand-in stayed in the book as one more track."""
        folder = os.path.join(self.st.get('path'), MARK, f'{i}-old')  # not the folder of a download: the next one may begin already
        if names:
            os.makedirs(folder, exist_ok=True)
        for name in names:
            try:
                os.replace(os.path.join(self.dir(i), name), os.path.join(folder, name))
            except FileNotFoundError:
                pass
        return folder

    def clear_aside(self):
        """What a restart has interrupted. Books go on from where they were, see clear_parts()."""
        mark = os.path.join(self.st.get('path'), MARK)
        if self.st.get('path') and os.path.isdir(mark):
            for name in os.listdir(mark):
                if re.fullmatch(r'\d+(-old|-text)', name):
                    shutil.rmtree(os.path.join(mark, name), ignore_errors=True)
            self.clear_parts()

    def clear_parts(self, only=None, everything=False):
        """Interrupted downloads that nobody will go on with: cancelled, done another way, or two weeks old. everything: the disk is full."""
        mark = os.path.join(self.st.get('path') or '/nowhere', MARK)
        rows = {r['id']: r for r in self.st.q("select id,asked,error,again_at from items where state='stub' and gone=0")}
        busy, auto = {*self.loading, *self.unfinished()}, self.st.get('download')['all']
        for name in os.listdir(mark) if os.path.isdir(mark) else []:
            if not name.isdigit() or int(name) in self.loading or only is not None and int(name) != only:
                continue
            folder, r = os.path.join(mark, name), rows.get(int(name))
            signs = glob.glob(os.path.join(glob.escape(folder), 't*', '*.torrent'))
            fresh = signs and max(map(os.path.getmtime, signs)) > time.time() - 14 * 86400
            if everything or only is not None or int(name) in busy or not r or not fresh or not (r['asked'] or r['again_at'] or auto or r['error'] == 'nobody_shares'):
                shutil.rmtree(folder, ignore_errors=True)

    def begin(self, i):
        with self.st.lock:
            self.st.set('unfinished', sorted({*self.unfinished(), i}))

    def finish(self, i):
        with self.st.lock:
            self.st.set('unfinished', sorted({*self.unfinished()} - {i}))

    def unfinished(self):
        x = self.st.get('unfinished')
        return x if isinstance(x, list) else [x] if x else []  # 0.11.5 kept one number

    def settle(self):
        """Do the notes of the module, the disk and Audiobookshelf agree? They may not after a power cut in the middle of a change,
        when files were deleted by hand, and after the versions before 0.11.5, which could leave the stand-in among the tracks."""
        if not self.cat or not os.path.isdir(os.path.join(self.st.get('path') or '/nowhere', MARK)):
            return
        self.take_texts()
        media = {x['id']: x['media'] for x in self.every_item(ask=self.api)}
        known = {i: x.get('numAudioFiles') for i, x in media.items()}
        lost = failed = False
        for r in self.st.q('select id,abs_id from items where abs_id is not null order by id'):
            if self.stopping:
                return
            i = r['id']
            if r['abs_id'] not in known:
                lost |= self.settle_lost(i, r['abs_id'])
            elif i in self.cat.editions and i not in self.loading and not self.only_text(i):
                try:
                    self.settle_one(i, r['abs_id'], known[r['abs_id']])
                except (OSError, Fail) as x:
                    log.warning('%s: files could not be put in order: %s', i, x)
                    failed = True
        self.settle_texts({i: x.get('ebookFormat') for i, x in media.items()})
        self.clear_parts()
        for i in self.unfinished():
            if not self.st.q('select 1 from items where id=?', i):
                self.finish(i)
        if failed:
            self.settle_at = time.time() + 600
        if lost:  # deleted from Audiobookshelf without the files: a scan brings the cards back
            with self.busy:
                self.scan(len(self.st.q('select id from items')))

    def settle_lost(self, i, abs_id):
        """Audiobookshelf has no such card. True: the folder is there, a scan will find it again."""
        with self.busy:
            if i in self.loading or self.st.q('select abs_id from items where id=?', i) != [{'abs_id': abs_id}]:
                return False
            try:  # the list may be older than the card
                self.api('GET', f'/api/items/{abs_id}')
                return False
            except urllib.error.HTTPError as x:
                if x.code != 404:
                    raise
            if os.path.isdir(self.dir(i)):
                return True
            self.forget(i)
            return False

    def forget(self, i):
        """Somebody has deleted the card in Audiobookshelf together with the files: so be it. Another change of the choice brings it back."""
        log.info('%s: deleted in Audiobookshelf', i)
        self.unshare(i)
        self.st.q('delete from files where item=?', i)
        self.st.q('delete from items where id=?', i)
        self.finish(i)

    def settle_one(self, i, abs_id, count):
        with self.busy:
            row, d = self.st.q('select state from items where id=?', i), self.dir(i)
            if not row or i in self.loading:
                return
            if not os.path.isdir(d):  # deleted by hand
                os.makedirs(d)
                self.write_meta(i, self.tr())
            files = self.st.q('select name,size,sec from files where item=? order by n', i)
            if row[0]['state'] == 'audio' and i not in self.unfinished() and self.tagged(i, d, files):
                files = self.st.q('select name,size,sec from files where item=? order by n', i)

            def there(name, size=None):
                path = os.path.join(d, name)
                return os.path.isfile(path) and (size is None or os.path.getsize(path) == size)
            whole, stub = bool(files) and all(there(f['name'], f['size']) for f in files), there(STUB)
            state, open_ = row[0]['state'], i in self.unfinished()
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
                self.begin(i)
                try:
                    if now == 'audio' and stub:
                        self.aside(i, [STUB])
                    self.api('POST', f'/api/items/{abs_id}/scan', timeout=600)
                finally:
                    shutil.rmtree(self.aside(i), ignore_errors=True)
                self.st.q('update items set state=?,asked=null,error=null where id=?', now, i)
            self.settle_tracks(i, abs_id, names, ours)
            self.finish(i)

    def tagged(self, i, d, files):
        """Somebody has written tags into the files, Audiobookshelf can do that itself: the sizes are new, the sound is as long as it was.
        Such a book stays, with its new files. A file that has become shorter is damaged, and the book is fetched again."""
        new = {}
        for f in files:
            path = os.path.join(d, f['name'])
            if not os.path.isfile(path):
                return False
            if os.path.getsize(path) != f['size']:
                if not self.sounds(path, f['sec']):
                    return False
                new[f['name']] = os.path.getsize(path)
        if not new:
            return False
        log.info('%s: the files were changed here, the sound is the same: %s', i, ', '.join(new))
        for name, size in new.items():
            self.st.q('update files set size=? where item=? and name=?', size, i, name)
        if self.p2p:
            self.count_uploads()
            self.p2p.keep(i, self.text_path(i))  # shared again as it is now
        return True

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
                    for r in self.st.q("select id,abs_id from items where state='stub' and gone=0 and (asked is null or night=1)"):
                        if r['abs_id'] in ids and r['abs_id'] not in self.refused:
                            failed = self.st.q('select error_at from items where id=? and error is not null and error_at>?', r['id'], int(time.time()) - 300)
                            if not failed:
                                self.st.q('update items set asked=?,asked_by=?,night=0,error=null,tries=0,again_at=null where id=?', int(time.time()), ids[r['abs_id']], r['id'])
                                self.wake.set()
                if time.time() - last_space > 60:
                    last_space = time.time()
                    self.rest_recs()
                    self.library_first()
                    self.watch_own()
                    self.watch_files()
                    self.wish_night()
                    if dl['space'] and self.free() < self.floor():
                        self.make_room(self.floor())
                    if self.job_due():
                        pass  # the library is being made: everything else waits for it
                    elif self.cat and not self.st.get('adult_marked'):
                        self.put('texts', self.mark_adult)
                    elif f'{(voice := self.stub_voice())} {KIND}' != self.st.get('stub_voice'):
                        self.put('voices', self.refresh_stubs, voice)
                    src = self.st.get('source')
                    if self.pending and src['kind'] == 'url' and src['auto_new'] and not self.doubtful() and not self.job_due() and not self.base:
                        self.put('update', self.apply_update)  # a restart came between
                    if src['kind'] == 'url' and src['auto_new'] and src['url'] and not self.base and (src['checked'] or 0) < time.time() - src['every'] * 3600:
                        self.check_source(True)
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
        job, base = self.job and dict(self.job), self.base_view()  # first: what is told of the catalog is then not older than they are
        s, src = self.st, self.st.get('source')
        lib = s.get('library')
        c = s.q("select sum(state<>'text') n,sum(state='audio') audio,sum(error is not null and error<>'low_space' and state='stub') failed,sum(evicted) evicted,sum(gone) gone,"
                "sum(state='stub' and gone=0 and (asked is not null or (? and auto=1 and evicted=0 and (error is null or error='low_space')))) waiting from items", int(s.get('download')['all']))[0]
        disk = None
        if s.get('path') and os.path.isdir(s.get('path')):
            d = shutil.disk_usage(s.get('path'))
            disk = dict(free=round(d.free / 1e9, 1), total=round(d.total / 1e9, 1))
        p = self.pending
        return dict(
            has_key=bool(s.get('key')), key_user=s.get('key_user'),
            source={k: src[k] for k in ('kind', 'url', 'file', 'auto_new', 'every', 'checked', 'error')},
            catalog=dict(name=self.cat.meta.get('name'), version=self.cat.meta['version'], voices=sum(e['kind'] == 'audio' for e in self.cat.editions.values()), texts=len([1 for i, e in self.cat.editions.items() if e['text'] and self.text_of(i)]), covers=self.covers_count()) if self.cat else None,
            pending=dict(version=p['version'], fresh=len(p['fresh']), take=len(p['take']), changed=len(p['changed']), gone=len(p['gone']), doubt=self.doubtful()) if p else None,
            path=s.get('path'), library=dict(lib, name=lib['name'] or self.tr()['library_name']), library_id=s.get('library_id'), library_missing=self.library_missing,
            download=s.get('download'), extras=s.get('extras'), one_card=s.get('one_card'), nested_series=s.get('nested_series'), done=s.get('done'),
            clock=time.strftime('%H:%M'), counts={k: v or 0 for k, v in c.items()}, texts=self.texts_count(), loading=len(self.loading), supported=self.supported(), disk=disk, low_space=self.low_space, job=job, base=base, last_base=s.get('last_base'), module=self.update_state())

    def choice(self, lang):
        if not self.cat:
            raise Fail('no_catalog')
        sel = self.st.get('sel')
        return dict(self.cat.for_page(self.tr(lang), self.shown()), sel=self.cat.expand(sel) if sel else self.cat.everything())

    def refresh_texts(self):
        """Rewrite metadata.json of every book, for example when ratings are switched."""
        with self.busy:
            tr, rows = self.tr(), self.st.q('select id from items where gone=0')
            for n, r in enumerate(rows):
                self.step('texts', n, len(rows))
                self.write_meta(r['id'], tr)
            self.scan(len(rows))

    def mark_adult(self):
        """Books for adults made by an earlier version get the mark by which Audiobookshelf hides them from those who may not see them."""
        tr, rows = self.tr(), [r for r in self.st.q('select id,abs_id,meta from items') if self.adult(r['id']) and not json.loads(r['meta'] or '{}').get('explicit')]
        for n in range(0, len(rows), 50):  # in parts, so that nobody waits; a scan of a big library would take long
            part = rows[n:n + 50]
            self.step('texts', n, len(rows))
            with self.busy:
                ids = [r['abs_id'] for r in part if r['abs_id']]
                there = self.api('POST', '/api/items/batch/get', {'libraryItemIds': ids})['libraryItems'] if ids else []  # one that is gone would spoil the whole part
                if there:
                    self.api('POST', '/api/items/batch/update', [{'id': x['id'], 'mediaPayload': {'metadata': {'explicit': True}}} for x in there], timeout=600)
                for r in part:
                    self.write_meta(r['id'], tr)
        self.st.set('adult_marked', True)
        if rows:
            log.info('%d books for adults are marked', len(rows))

    # ---------- commands ----------
    def command(self, name, x, token):
        s = self.st
        if name == 'key':
            self.set_key(token, (x.get('key') or '').strip())
        elif name == 'source':
            every = x.get('every', s.get('source')['every'])
            if not isinstance(every, int) or not 1 <= every <= 168:
                raise Fail('bad_hours')
            s.merge('source', auto_new=bool(x.get('auto_new', True)), every=every)
            if x.get('path') and x['path'] != s.get('path'):
                self.set_folder(x['path'])
            url = (x.get('url') or '').strip()
            file = (x.get('file') or '').strip()  # a path on this server
            if x.get('kind') == 'file' and file:
                if not os.path.isabs(file) or not os.path.exists(file):
                    raise Fail('base_no_file', path=file)
                self.base_start(file, kind='file')
            elif x.get('kind') == 'url' and url and (url != s.get('source')['url'] or s.get('source')['kind'] != 'url' or not self.cat or x.get('again')):
                self.base_start(url)
            elif x.get('kind') == 'url' and self.pending and s.get('source')['auto_new'] and not self.doubtful():
                self.put('update', self.apply_update)  # switched on while a version was waiting
            if self.cat and s.get('path'):
                self.did(2)
        elif name == 'folder':
            return self.check_folder(x.get('path'))
        elif name == 'check':
            self.check_source()
        elif name == 'uploaded':
            self.sent_all([re.sub(r'[^\w.-]+', '_', str(n), flags=re.ASCII).lstrip('._-')[-120:] for n in x['files']])
        elif name == 'base':
            {'pause': self.base_pause, 'go': self.base_go_on, 'forget': self.base_forget}[x['do']]()
        elif name == 'pause':
            self.pause(x['on'])
        elif name == 'job':
            {'go': self.job_now, 'stop': self.job_drop}[x['do']]()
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
            dl = dict(texts=bool(x.get('texts', s.get('download')['texts'])), all=bool(x['all']), space=bool(x['space']), min_free_gb=max(1, int(x['min_free_gb'])),
                      night=bool(x.get('night', s.get('download')['night'])), night_hour=min(23, max(0, int(x.get('night_hour', s.get('download')['night_hour'])))))
            dl['fresh'] = dl['all'] and bool(x['fresh'])
            dl['listen'] = not dl['fresh'] and bool(x['listen'])
            if dl['all'] and not s.get('download')['all']:
                s.q('update items set auto=1,error=null')
            s.set('download', dl)
            self.low_space = None
            self.did(6)
            self.wake.set()
            self.text_wake.set()
        elif name == 'p2p':
            self.set_p2p(x)
        elif name == 'extras':
            before = s.get('extras')
            lists = {k: bool(x.get(k, x['stops'])) for k in ('stops_own', 'stops_common')}
            s.set('extras', dict(ratings=bool(x['ratings']), **{k: bool(x['ratings']) and bool(x[k]) for k in ('community', 'own')}, stops=any(lists.values()), **lists, recs=bool(x.get('recs', before['recs']))))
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
            s.q("update items set asked=?,tries=0,again_at=null,error=null where error is not null", int(time.time()))
            s.q("delete from texts where state='failed' and again_at is null")
            s.q("update texts set state='asked',asked=?,tries=0,again_at=null,error=null where state='failed'", int(time.time()))
            self.text_wake.set()
            self.wake.set()
        elif name == 'addon':
            return self.addon_command(x)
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
                marks = {p['libraryItemId']: (bool(p.get('isFinished')), max(p.get('progress') or 0, p.get('ebookProgress') or 0), p.get('lastUpdate') or 0) for p in me.get('mediaProgress') or []
                         if p.get('isFinished') or (p.get('currentTime') or 0) > 300 or (p.get('ebookProgress') or 0) > .03}
                me = dict(heard=heard, marks=marks) | {x: me.get(x) for x in ('id', 'type', 'username', 'permissions', 'librariesAccessible', 'itemTagsSelected')}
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
                return self.reply(200, {'version': VERSION, 'busy': bool(mod.base_busy() and mod.base['stage'] in ('unzip', 'open', 'take') or mod.loading or mod.texts_now or mod.working() or mod.playing())})
            if url.path.startswith('/picture/'):  # only for Audiobookshelf itself and only while it is asked for
                x = mod.people_picture(url.path)
                if not x:
                    return self.reply(404, {'error': 'not_found'})
                self.send_response(200)
                self.send_header('Content-Type', x[0])
                self.send_header('Content-Length', str(len(x[1])))
                self.end_headers()
                return self.wfile.write(x[1])
            q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
            me = self.visitor(admin=not url.path.startswith('/my/'))
            if not me:
                return
            if url.path == '/my/item':
                mod.wish_tend(me, self.token)
                self.run(lambda: mod.about(me, q.get('id'), q.get('lang')))
            elif url.path == '/my/voices':
                self.run(lambda: mod.voices(me, q.get('item')))
            elif url.path == '/my/authors':
                self.run(lambda: mod.authors(me))
            elif url.path == '/my/active':
                mod.wish_tend(me, self.token)
                self.run(lambda: mod.active(me))
            elif url.path == '/my/wishes':
                self.run(lambda: mod.wish_page(me, self.token))
            elif url.path == '/my/version':
                self.run(lambda: mod.version_note(me))
            elif url.path == '/my/stops':
                self.run(lambda: mod.stops(me))
            elif url.path == '/my/search':
                self.run(lambda: mod.search(q.get('q', ''), q.get('lang')))
            elif url.path == '/state':
                self.run(mod.view)
            elif url.path == '/addons':
                self.run(mod.addons_view)
            elif url.path == '/transfers':
                self.run(mod.transfers)
            elif url.path == '/choice':
                self.run(lambda: mod.choice(q.get('lang')))
            else:
                self.reply(404, {'error': 'not_found'})

        def do_POST(self):
            n = self.headers.get('Content-Length')
            if self.path == '/my/news' and n and int(n) < 1 << 16:  # with the key of a phone, not with that of a person
                news = mod.wish_news(self.headers.get('Authorization', '')[7:], json.loads(self.rfile.read(int(n)) or b'{}'))
                return self.reply(200, {'ok': True, 'data': news}) if news else self.reply(403, {'ok': False, 'error': 'forbidden', 'params': {}})
            me = self.visitor(admin=not self.path.startswith('/my/'))
            if not me:
                self.close_connection = True
                return
            if self.path.partition('?')[0] == '/upload':
                q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).items()}
                self.close_connection = True
                return self.run(lambda: self.upload(q))
            if n is None or int(n) > 32 << 20:
                self.close_connection = True
                return self.reply(413, {'error': 'too_big'})
            raw = self.rfile.read(int(n))
            mine = {'/my/rate': mod.rate, '/my/stop': mod.stop, '/my/download': mod.want, '/my/cancel': mod.cancel, '/my/text': mod.text_command, '/my/cards': lambda me, x: mod.cards(me, x, token), '/my/wish': lambda me, x: mod.wish(me, x, token), '/my/remove': mod.remove_files, '/my/hide': mod.hide,
                    '/my/main': mod.main, '/my/uploaded': mod.uploaded, '/my/page': lambda me, x: mod.page(me, x, token), '/my/pick': lambda me, x: mod.pick_page(me, x, token), '/my/series': lambda me, x: mod.series_page(me, x, token), '/my/similar': lambda me, x: mod.similar(me, x, token)}.get(self.path)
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

        def upload(self, q):
            """A file of a catalog: in pieces (at: where this one begins), or the whole of it at once."""
            name = re.sub(r'[^\w.-]+', '_', os.path.basename(q.get('name') or ''), flags=re.ASCII).lstrip('._-')[-120:] or 'catalog'
            if 'at' in q:
                return mod.sent(name, int(q['size']), q.get('mark') or '', int(q['at']), self.chunks())
            mod.sent(name, int(self.headers.get('Content-Length') or 0), str(time.time()), 0, self.chunks())
            mod.sent_all([name])
            return mod.view()
    return H


def own_name(n, name):
    """001.mp3, 002.mp3: Audiobookshelf takes the order of the chapters from the first digits."""
    return f'{n + 1:03d}{os.path.splitext(name)[1].lower() or ".mp3"}'


def export(cfg):
    """SQL for the catalog's keeper: the files and the link of every recording this server shares."""
    st = State(cfg.data)
    try:
        index = json.load(open(os.path.join(cfg.data, 'torrents', 'index.json'), encoding='utf-8'))
    except FileNotFoundError:
        sys.exit('Nothing is shared yet')
    cat = Catalog(os.path.join(cfg.data, 'catalog.sqlite'))
    text = lambda v: 'NULL' if v is None else str(v) if isinstance(v, (int, float)) else "'" + str(v).replace('\\', '\\\\').replace("'", "''") + "'"  # noqa: E731
    n = 0
    print('START TRANSACTION;')
    for r in st.q("select id from items where state='audio' order by id"):
        i, e = r['id'], cat.editions.get(r['id'])
        sound = {f"{i % 100:02d}/{i}/{f['name']}" for f in st.q('select name from files where item=?', i)}
        h = next((h for h, books in index.items() if set(books.get(str(i), {}).values()) == sound), None)
        if not h or not e or any(h in m['link'].upper() for m in e['magnets']):
            continue
        if not e['files']:
            for f in st.q('select * from files where item=? order by n', i):
                print('INSERT INTO files (edition_id,file_path,sort_order,title,duration_seconds,file_size_bytes,extension,mime_type) VALUES '
                      f"({i},{text(f'{i % 100:02d}/{i}/' + f['name'])},{f['n'] + 1},{text(f['title'])},{round(f['sec'] or 0) or 'NULL'},{f['size']},'mp3','audio/mpeg');")
        print("INSERT INTO book_resources (edition_id,source_name,external_id,external_type,out_api) VALUES "
              f"({i},'magnet_internal','{h}','audio','magnet:?xt=urn:btih:{h}');")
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
