"""BitTorrent part of the module: downloading by magnet links and sharing what is on the disk.

Privacy first. Connections are encrypted or not made at all, only TCP is used (the header of uTP
is readable), trackers are asked over https only, DHT (its requests are readable) works only inside a VPN or when the administrator
turns it on, the client does not name itself. What this cannot hide: the provider still sees that the server
exchanges data with many addresses. Only a VPN hides that, see `interface` and `proxy`.

One torrent may carry several books, so torrents are kept by hash and every book adds its files.
"""
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
import urllib.parse

import libtorrent as lt

log = logging.getLogger('p2p')
TRACKERS = [
    'https://tracker.pmman.tech:443/announce', 'https://tracker.zhuqiy.com:443/announce', 'https://tr.nyacat.pw:443/announce',
    'https://tracker.7471.top:443/announce', 'https://t.213891.xyz:443/announce',
]
FLAGS = lt.torrent_flags
SOUND = ('.mp3', '.m4b', '.m4a', '.ogg', '.opus', '.flac', '.aac')
TEXT = ('.epub', '.pdf', '.mobi', '.azw3', '.cbz', '.cbr', '.fb2', '.fb2.zip')


# One who has come for a torrent, or who turned out to have the whole of it. Connections of this server to itself and to those who have something else are not such.
CAME = re.compile('incoming connection to peer|upload to upload connection')


class NoPeers(Exception):
    pass


class NoFiles(Exception):
    """The torrent has nothing of what was asked for."""


class NotOneBook(NoFiles):
    """Much more sound than the book has: a collection, and the link does not say which files are the book."""


def numbers(link):
    """Which files a link asks for: &so=0,2,4-8. None: it does not say."""
    out = set()
    for part in ','.join(urllib.parse.parse_qs(urllib.parse.urlsplit(link).query).get('so', [])).split(','):
        m = re.fullmatch(r'(\d{1,6})(?:-(\d{1,6}))?', part.strip())
        if m:
            out.update(range(int(m[1]), int(m[2] or m[1]) + 1))
    return out or None


def natural(path):
    """2.mp3 goes before 10.mp3"""
    return [(1, int(x), '') if x.isdigit() else (2, 0, x) for x in re.findall(r'\d+|\D+', path.lower())]


def is_vpn(name):
    """A tunnel (tun, tap, WireGuard, ppp): what goes into it is encrypted for the provider."""
    try:
        with open(f'/sys/class/net/{name}/type') as f:
            return f.read().strip() in ('65534', '512') or os.path.exists(f'/sys/class/net/{name}/tun_flags')
    except OSError:
        return False


def network(cfg):
    """Administrator's settings -> libtorrent settings."""
    x = {
        'out_enc_policy': 0, 'in_enc_policy': 0, 'allowed_enc_level': 2, 'prefer_rc4': True,  # 0: forced, 2: the whole stream
        'enable_incoming_utp': False, 'enable_outgoing_utp': False,
        'anonymous_mode': True, 'user_agent': '', 'peer_fingerprint': '-XX0000-', 'validate_https_trackers': True,
        'enable_dht': bool(cfg['dht']) or is_vpn(cfg['interface']), 'dht_privacy_lookups': True, 'enable_lsd': False,
        'enable_upnp': not cfg['interface'] and not cfg['proxy_host'], 'enable_natpmp': not cfg['interface'] and not cfg['proxy_host'],
        'announce_to_all_trackers': True, 'announce_to_all_tiers': True,
        'active_downloads': -1, 'active_seeds': -1, 'active_limit': -1, 'connections_limit': 200,
        'download_rate_limit': int(cfg['down_mb'] * 1e6), 'upload_rate_limit': int(cfg['up_mb'] * 1e6),
        'outgoing_interfaces': cfg['interface'],
        'listen_interfaces': f"{cfg['interface']}:{cfg['port']}" if cfg['interface'] else f"{cfg.get('address', '0.0.0.0')}:{cfg['port']}",
        'proxy_type': 0,
    }
    if cfg['proxy_host']:
        x.update(proxy_type=3 if cfg['proxy_user'] else 2, proxy_hostname=cfg['proxy_host'], proxy_port=int(cfg['proxy_port']),
                 proxy_username=cfg['proxy_user'], proxy_password=cfg['proxy_password'], proxy_hostnames=True,
                 proxy_peer_connections=True, proxy_tracker_connections=True, listen_interfaces='', enable_dht=False)
    return x


def info_hash(ti):
    return str(ti.info_hashes().v1).upper()


def make_torrent(root, folder, files, names=None, at=None, pieces=1500, biggest=1 << 22, tell=lambda: None):
    """The same files give everybody the same hash: sorted names, fixed piece size, nothing else inside.
    names: how the files are called in the torrent, if not as on the disk. at: where they lie, if not in root/folder."""
    fs = lt.file_storage()
    total = sum(n for _, n in files)
    for name, (_, size) in zip(names or [n for n, _ in files], files):
        fs.add_file(f'{folder}/{name}', size)
    piece = 1 << 16
    while piece < biggest and total / piece > pieces:
        piece *= 2
    t = lt.create_torrent(fs, piece, lt.create_torrent.v1_only)
    rest, number = b'', 0
    for name, _ in files:
        with open(os.path.join(at or os.path.join(root, folder), name), 'rb') as f:
            tell()
            while part := f.read(piece - len(rest)):
                rest += part
                if len(rest) == piece:
                    t.set_hash(number, hashlib.sha1(rest).digest())
                    rest, number = b'', number + 1
    if rest:
        t.set_hash(number, hashlib.sha1(rest).digest())
    return lt.bencode(t.generate())


class P2P:
    def __init__(self, folder, cfg, trackers=None, peers=()):
        """folder: where .torrent files are kept, with an index of which book uses which file"""
        self.folder, self.trackers, self.peers = folder, trackers or TRACKERS, peers
        self.plain = bool(trackers)  # given explicitly, for tests
        os.makedirs(folder, exist_ok=True)
        self.lock, self.hearing, self.nodes = threading.RLock(), threading.Lock(), None
        self.index_file = os.path.join(folder, 'index.json')
        try:
            self.index = json.load(open(self.index_file, encoding='utf-8'))
        except (OSError, ValueError):
            self.index = {}  # {hash: {book id: {file number in the torrent: path in the library}}}
        self.handles, self.errors, self.library = {}, {}, None
        self.known, self.near = {}, {}  # {hash: what is inside}, {hash: addresses}: several books from one torrent do not look for the same again
        self.met = {}  # {hash: addresses}: who has come for what is offered
        self.offered = {}  # {hash: path}: what is shared and is not a book, the catalog itself
        kinds = lt.alert.category_t  # libtorrent 2.1 has neither set_alert_mask() nor status() of a session, the older ones know this way too
        self.session = lt.session(dict(network(cfg), alert_mask=int(kinds.error_notification | kinds.tracker_notification | kinds.status_notification | kinds.connect_notification)))
        self.listen_error, self.tracker_ok, self.taking = None, 0, set()
        self.asked, self.people = {}, {}  # {hash: when the trackers were asked}; {hash: what they said and what we see}
        if self.plain:
            self.session.apply_settings({'ssrf_mitigation': False})  # the tracker of a check is on this machine

    def apply(self, cfg):
        self.session.apply_settings(network(cfg))

    # ---------- sharing ----------
    def _save(self):
        with open(self.index_file + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(self.index, f)
        os.replace(self.index_file + '.tmp', self.index_file)

    def start(self, library):
        """Share everything that is still on the disk."""
        with self.lock:
            self.library = library
            for h in list(self.index):
                self._open(h)

    def _edges(self, h):
        """A piece on the border with a file that was not wanted: libtorrent keeps the foreign half in a file of its own.
        Without it this piece could not be given to others."""
        return os.path.join(self.library, f'.{h.lower()}.parts')

    def add(self, book, torrent, files, edges=None):
        """files: {number in the torrent: path inside the library}"""
        h = info_hash(lt.torrent_info(lt.bdecode(torrent)))
        with self.lock:
            if edges and os.path.exists(edges):
                self._close(h)
                if not os.path.exists(self._edges(h)):  # of another book from the same torrent
                    os.replace(edges, self._edges(h))
            path = os.path.join(self.folder, h + '.torrent')
            with open(path + '.tmp', 'wb') as f:
                f.write(torrent)
            os.replace(path + '.tmp', path)
            mine = self.index.setdefault(h, {}).setdefault(str(book), {})  # the text of a book may have come before its sound, or after it
            mine.update({str(k): v for k, v in files.items()})
            self._save()
            self._open(h)
        return h

    def keep(self, book, paths=()):
        """Of the files of a book only these stay shared; the others are about to be removed or changed."""
        with self.lock:
            for h in [h for h, books in self.index.items() if str(book) in books]:
                files = self.index[h][str(book)]
                left = {k: v for k, v in files.items() if v in paths}
                if left == files:
                    continue
                self._close(h)
                if left:
                    self.index[h][str(book)] = left
                    self._save()
                    self._open(h)
                else:
                    self._forget(h, book)

    def _forget(self, h, book):
        del self.index[h][str(book)]
        self._close(h)
        if self.index[h]:
            self._open(h)
        else:
            del self.index[h]
            for path in (os.path.join(self.folder, h + '.torrent'), self._edges(h)):
                try:
                    os.remove(path)
                except FileNotFoundError:
                    pass
        self._save()

    def tidy(self, book):
        """Links to what the folder of a book was before: they cannot be shared any more."""
        with self.lock:
            for h in [h for h, books in self.index.items() if str(book) in books and h not in self.handles and h not in self.taking]:
                self._forget(h, book)

    def drop(self, book):
        """Stop sharing a book; its files are about to be removed."""
        with self.lock:
            for h in [h for h, books in self.index.items() if str(book) in books]:
                self._forget(h, book)

    def rename(self, book, new, old_folder, folder, move):
        """The folder of a book gets another name: it stays shared as it was."""
        with self.lock:
            mine = [h for h, books in self.index.items() if str(book) in books]
            for h in mine:
                self._close(h)
            try:
                move()
                for h in mine:
                    self.index[h][str(new)] = {k: folder + v[len(old_folder):] for k, v in self.index[h].pop(str(book)).items()}
                self._save()
            finally:  # not renamed: shared from where it is
                for h in mine:
                    self._open(h)

    def offer(self, torrent, path):
        """Share something that is not of a book: the catalog. path: its file, or the folder with its parts."""
        ti = lt.torrent_info(lt.bdecode(torrent))
        h, fs, whole = info_hash(ti), ti.files(), os.path.isdir(path)
        names = [os.path.basename(fs.file_path(k)) for k in range(ti.num_files())]
        if whole and len(names) == 1 and not os.path.exists(os.path.join(path, names[0])):  # one archive, kept under another name
            names = sorted(os.listdir(path))[:1]
        folder = path if whole else os.path.dirname(path)
        if not whole:
            names = [os.path.basename(path)] if len(names) == 1 else []
        if not names or any(not os.path.isfile(p := os.path.join(folder, n)) or os.path.getsize(p) != fs.file_size(k) for k, n in enumerate(names)):
            raise OSError(f'{path} is not what the torrent describes')
        with self.lock:
            self._close(h)
            for k, n in enumerate(names):
                ti.rename_file(k, n)
            p = lt.add_torrent_params()
            p.ti, p.save_path = ti, folder
            p.flags = p.flags & ~(FLAGS.auto_managed | FLAGS.paused) | FLAGS.seed_mode
            self._people(p)
            self.handles[h] = self.session.add_torrent(p)
            self.offered[h] = path
            self._call(self.handles[h])
        return h

    def withdraw(self, h):
        with self.lock:
            if self.offered.pop(h, None):
                self._close(h)

    def _close(self, h):
        t = self.handles.pop(h, None)
        if t:
            self.session.remove_torrent(t)
            for _ in range(50):  # wait until the files are closed
                if not self.session.find_torrent(lt.sha1_hash(bytes.fromhex(h))).is_valid():
                    break
                time.sleep(.1)

    def _open(self, h):
        self._close(h)
        try:
            ti = lt.torrent_info(os.path.join(self.folder, h + '.torrent'))
        except RuntimeError as x:
            log.warning('%s: %s', h, x)
            return
        ours = {int(k): v for files in self.index[h].values() for k, v in files.items()}
        n = ti.num_files()
        for k, v in ours.items():
            path = os.path.join(self.library, v)
            if k >= n or not os.path.isfile(path) or os.path.getsize(path) != ti.files().file_size(k):
                log.warning('%s: %s is missing or changed, not shared', h, v)
                return
            ti.rename_file(k, v)
        p = lt.add_torrent_params()
        p.ti = ti
        p.save_path = self.library
        p.file_priorities = [4 if k in ours else 0 for k in range(n)]
        p.flags &= ~(FLAGS.auto_managed | FLAGS.paused)
        if len(ours) == n:
            p.flags |= FLAGS.seed_mode  # everything is here; pieces are verified when somebody asks for them
        self._people(p)
        self.handles[h] = self.session.add_torrent(p)
        self._call(self.handles[h])

    def _people(self, p):
        own = [x for x in p.trackers if x.startswith('https://') or self.plain]
        p.trackers = list(dict.fromkeys(own + self.trackers))  # a tracker without https would show the hash to the provider

    def _call(self, h):
        for a, b in self.peers:
            h.connect_peer((a, int(b)))

    # ---------- downloading ----------
    def _who(self, t):
        """(addresses known, nodes of the DHT): nobody has it, or nobody answers?"""
        s, own = t.status(), sum(1 for _ in self.peers or [])
        return max(0, s.list_peers - own), self._nodes() if self.session.is_dht_running() else None

    def _nodes(self):
        """How many nodes of the DHT are known. libtorrent answers with an alert, and another thread may be the one that reads it."""
        self.nodes = None
        self.session.post_session_stats()
        for _ in range(15):
            self._hear()
            if self.nodes is not None:
                break
            time.sleep(.2)
        return self.nodes or 0

    def fetch(self, link, want, folder, progress, stop, wait=180, find=None, old=None, limit=None, skip=None, room=None):
        """Take from a torrent the files of one book. want: {name: size}; None: the sound and the text in it, or of them those whose numbers
        are in the link (so=, BEP 53); 'text': only the text; 'catalog': an archive with the catalog. find: how long to look for somebody. limit: more than this is not one book.
        skip: function(name, size) -> this part of the catalog is here already; room: called with how much is to come and how much is here.
        old: files of an earlier copy, in order; what is the same in them is not downloaded.
        What an earlier attempt has left in the folder is looked through, and only the rest is downloaded.
        Returns ({name: path}, torrent, {name: number in the torrent}, path of the border pieces)."""
        p = lt.parse_magnet_uri(link)
        h = str(p.info_hashes.v1).upper()
        ti = self._begun(folder, h)
        if not ti:
            shutil.rmtree(folder, ignore_errors=True)
            os.makedirs(folder)
            ti = self.known.get(h)
        p.save_path = folder
        p.flags &= ~(FLAGS.auto_managed | FLAGS.paused)
        self._people(p)
        t = None
        with self.lock:
            shared = h in self.handles
            self.taking.add(h)
            self._close(h)  # the same torrent may already be shared for another book
            if not ti:
                t = self.session.add_torrent(p)
        try:
            started = time.time()
            while t and not t.status().has_metadata:
                # everything is wanted until the file list is known: a node that wants nothing gets disconnected
                self._pause(t, stop, .1)
                if time.time() - started > (find or wait):
                    raise NoPeers(*self._who(t))
            ti = self.known[h] = ti or t.torrent_file()
            while len(self.known) > 100:
                self.known.pop(next(iter(self.known)))
            fs, found = ti.files(), {}
            only = numbers(link)
            kinds = TEXT if want == 'text' else SOUND + TEXT
            rows = [(fs.file_path(k).replace('\\', '/'), k) for k in range(fs.num_files())]
            if want == 'catalog':
                parts = any(p.rsplit('/', 1)[-1] == 'manifest.json' for p, _ in rows)
                found = {p: k for p, k in rows if (not skip(p.rsplit('/', 1)[-1], fs.file_size(k)) if parts else p.endswith('.tar') and len(rows) == 1)}
                if found:
                    some = sum(fs.file_size(k) for k in found.values())
                    room(some, fs.total_size() - some)
            elif isinstance(want, dict):
                for path, k in rows:
                    name = path.rsplit('/', 1)[-1]
                    if name not in found and want.get(name) == fs.file_size(k):
                        found[name] = k
            else:
                for path, k in sorted(rows, key=lambda x: natural(x[0])):
                    if path.lower().endswith(kinds) and (not only or k in only) and fs.file_size(k):
                        found[path] = k
                if limit and sum(fs.file_size(k) for k in found.values()) > limit:
                    raise NotOneBook
            if not found:
                raise NoFiles
            catalog, want = want == 'catalog', {n: fs.file_size(k) for n, k in found.items()}
            if not t or len(found) < fs.num_files() or old:
                people = {x.ip for x in t.get_peer_info()} if t else set()
                people |= self.near.get(h, set())
                with self.lock:
                    if t:  # start again with the choice made: what came before it would lie among the files as a leftover
                        self.handles[h], t = t, None
                        self._close(h)
                        shutil.rmtree(folder, ignore_errors=True)
                        os.makedirs(folder)
                    pairs = [p for kind in (SOUND, TEXT) for p in zip([k for n, k in found.items() if n.lower().endswith(kind)], [x for x in old or [] if x.lower().endswith(kind)])]
                    for k, path in pairs:  # libtorrent looks through what lies there first
                        to = os.path.join(folder, fs.file_path(k))
                        os.makedirs(os.path.dirname(to), exist_ok=True)
                        if not os.path.exists(to):
                            shutil.copyfile(path, to)
                    q = lt.add_torrent_params()
                    q.ti, q.save_path, q.flags = ti, folder, p.flags
                    q.file_priorities = [4 if k in found.values() else 0 for k in range(fs.num_files())]
                    q.trackers = p.trackers
                    t = self.session.add_torrent(q)
                for x in people:
                    t.connect_peer(x)
            torrent = lt.bencode({b'info': lt.bdecode(ti.info_section())})
            with open(os.path.join(folder, h + '.torrent'), 'wb') as f:  # the sign for _begun()
                f.write(torrent)
            total, best, moved = sum(want[n] for n in found), 0, time.time()
            while True:
                have = t.file_progress()
                done, s = sum(have[k] for k in found.values()), t.status()
                looks = s.state in (s.states.checking_files, s.states.checking_resume_data)
                progress(done, s.download_payload_rate, s.num_peers, total, *([s.progress if looks else None] if catalog else []))
                if s.errc.value():
                    raise OSError(s.errc.message())
                if done >= total:
                    self.near[h] = {x.ip for x in t.get_peer_info()} or self.near.get(h, set())
                    break
                if done > best or looks:
                    best, moved = max(best, done), time.time()
                if time.time() - moved > wait * 2:
                    raise NoPeers(*self._who(t))
                self._pause(t, stop)
            t.flush_cache()
            time.sleep(1)
            return {n: os.path.join(folder, fs.file_path(k)) for n, k in found.items()}, torrent, found, os.path.join(folder, f'.{h.lower()}.parts')
        finally:
            with self.lock:
                if t:
                    self.handles[h] = t
                    self._close(h)
                self.taking.discard(h)
                if shared:
                    self._open(h)

    @staticmethod
    def _begun(folder, h):
        """The torrent an interrupted download of this folder has left, if it is the same one. Its pieces are checked by their hashes."""
        path = os.path.join(folder, h + '.torrent')
        if os.path.isfile(path):
            try:
                ti = lt.torrent_info(path)
                return ti if info_hash(ti) == h else None
            except RuntimeError:
                pass
        return None

    def _pause(self, t, stop, seconds=.5):
        if stop():
            raise InterruptedError
        if t.status().num_peers == 0:
            self._call(t)
        time.sleep(seconds)

    # ---------- what is going on ----------
    def _hear(self):
        """What libtorrent reports. The next pop_alerts() destroys these alerts, so one thread at a time."""
        with self.hearing:
            for a in self.session.pop_alerts():
                if isinstance(a, lt.session_stats_alert):
                    self.nodes = a.values.get('dht.dht_nodes', 0)
                elif isinstance(a, lt.listen_failed_alert):
                    self.listen_error = a.error.message() if hasattr(a, 'error') else str(a)
                elif isinstance(a, lt.listen_succeeded_alert):
                    self.listen_error = None
                elif isinstance(a, lt.tracker_reply_alert):
                    self.tracker_ok = time.time()
                elif isinstance(a, (lt.peer_connect_alert, lt.peer_disconnected_alert)) and CAME.search(a.message()) and a.handle.is_valid() and (h := str(a.handle.info_hash()).upper()) in self.offered:
                    self.met.setdefault(h, set()).add(a.endpoint[0])  # who takes the catalog, or has it

    def view(self):
        """Totals and one row per book."""
        self._hear()
        people = {}
        rows, total = {}, dict(up=0, uploaded=0, peers=0, encrypted=0, incoming=False, torrents=0)
        with self.lock:
            handles = dict(self.handles)
            index = {h: list(b) for h, b in self.index.items()}
        for h, t in handles.items():
            if not t.is_valid():
                continue
            s = t.status()
            total['torrents'] += 1
            total['up'] += s.upload_payload_rate
            total['uploaded'] += s.total_payload_upload
            total['peers'] += s.num_peers
            total['incoming'] = total['incoming'] or s.has_incoming
            if s.num_peers:
                total['encrypted'] += sum(1 for x in t.get_peer_info() if x.flags & lt.peer_info.rc4_encrypted)
            state = 'error' if s.errc.value() else 'checking' if s.state in (s.states.checking_files, s.states.checking_resume_data) else 'shared'
            people[h] = dict(state=state, up=s.upload_payload_rate, uploaded=s.total_payload_upload, peers=s.num_peers, **self._said(t, s))
            for b in index.get(h, []):
                r = rows.setdefault(int(b), dict(state=state, up=0, uploaded=0, peers=0, hash=h))  # a book may be shared under two hashes
                r.update(up=r['up'] + s.upload_payload_rate, uploaded=r['uploaded'] + s.total_payload_upload, peers=r['peers'] + s.num_peers)
                if state == 'error' or r['state'] == 'checking':
                    r['state'] = state
        total.update(listen_error=self.listen_error, port=self.session.listen_port(), tracker=int(self.tracker_ok))
        self.people = people
        return rows, total

    @staticmethod
    def _said(t, s):
        """What the trackers know of everybody: how many have the whole, how many are downloading, how many have downloaded.
        The same people are on all the trackers, so it is the greatest number, not the sum. None: no tracker has said."""
        names = 'scrape_complete', 'scrape_incomplete', 'scrape_downloaded'
        heard = []
        for x in t.trackers():
            for y in [x, *(z for p in x.get('endpoints', []) for z in p.get('info_hashes', []))]:
                # libtorrent says -1, 0 or 0xffffff where nobody has answered yet
                n = [v if isinstance(v := y.get(k, -1), int) and 0 <= v < 0xffffff else None for k in names]
                if s.is_seeding and n[0] == 0:
                    continue  # this server has the whole and is not counted: such a tracker (t.213891.xyz) takes it for one who downloads
                heard.append(n)
        top = [max([n[k] for n in heard if n[k] is not None], default=None) for k in range(3)]
        return dict(seeds=top[0], leechers=top[1], downloaded=top[2])

    def ask(self, some=20, again=int(os.environ.get('FL_P2P_ASK') or 900)):
        """Ask the trackers how many people have downloaded each torrent; they do not say it by themselves."""
        now = time.time()
        with self.lock:
            for h, t in [(h, t) for h, t in self.handles.items() if self.asked.get(h, 0) < now - again][:some]:
                self.asked[h] = now
                for k in range(len(t.trackers())):
                    t.scrape_tracker(k)

    def magnet(self, h, name=''):
        """A link for any BitTorrent program: it names the trackers where this server is known."""
        return 'magnet:?xt=urn:btih:' + h + (f'&dn={urllib.parse.quote(name)}' if name else '') + ''.join('&tr=' + urllib.parse.quote(x, safe='') for x in self.trackers)

    def of(self, book):
        with self.lock:
            return {h for h, books in self.index.items() if str(book) in books}

    def paths(self):
        """Everything that is shared"""
        with self.lock:
            return {path for books in self.index.values() for files in books.values() for path in files.values()}
