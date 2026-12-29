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
import shutil
import threading
import time

import libtorrent as lt

log = logging.getLogger('p2p')
TRACKERS = [
    'https://tracker.pmman.tech:443/announce', 'https://tracker.zhuqiy.com:443/announce', 'https://tr.nyacat.pw:443/announce',
    'https://tracker.7471.top:443/announce', 'https://t.213891.xyz:443/announce',
]
FLAGS = lt.torrent_flags


class NoPeers(Exception):
    pass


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


def make_torrent(root, folder, files, names=None):
    """The same files give everybody the same hash: sorted names, fixed piece size, nothing else inside.
    names: how the files are called in the torrent, if not as on the disk."""
    fs = lt.file_storage()
    total = sum(n for _, n in files)
    for name, (_, size) in zip(names or [n for n, _ in files], files):
        fs.add_file(f'{folder}/{name}', size)
    piece = 1 << 16
    while piece < 1 << 22 and total / piece > 1500:
        piece *= 2
    t = lt.create_torrent(fs, piece, lt.create_torrent.v1_only)
    rest, number = b'', 0
    for name, _ in files:
        with open(os.path.join(root, folder, name), 'rb') as f:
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
        self.lock = threading.RLock()
        self.index_file = os.path.join(folder, 'index.json')
        try:
            self.index = json.load(open(self.index_file, encoding='utf-8'))
        except (OSError, ValueError):
            self.index = {}  # {hash: {book id: {file number in the torrent: path in the library}}}
        self.handles, self.errors, self.library = {}, {}, None
        self.session = lt.session(network(cfg))
        self.session.set_alert_mask(lt.alert.category_t.error_notification | lt.alert.category_t.tracker_notification | lt.alert.category_t.status_notification)
        self.listen_error, self.tracker_ok = None, 0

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
            self.index.setdefault(h, {})[str(book)] = {str(k): v for k, v in files.items()}
            self._save()
            self._open(h)
        return h

    def drop(self, book):
        """Stop sharing a book; its files are about to be removed."""
        with self.lock:
            for h in [h for h, books in self.index.items() if str(book) in books]:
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
    def fetch(self, link, want, folder, progress, stop, wait=180):
        """Take from a torrent the files of one book. want: {name: size}.
        Returns ({name: path}, torrent, {name: number in the torrent}, path of the border pieces)."""
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(folder)
        p = lt.parse_magnet_uri(link)
        h = str(p.info_hashes.v1).upper()
        p.save_path = folder
        p.flags &= ~(FLAGS.auto_managed | FLAGS.paused)
        self._people(p)
        with self.lock:
            shared = h in self.handles
            self._close(h)  # the same torrent may already be shared for another book
            t = self.session.add_torrent(p)
        try:
            started = time.time()
            while not t.status().has_metadata:
                # everything is wanted until the file list is known: a node that wants nothing gets disconnected
                self._pause(t, stop, .1)
                if time.time() - started > wait:
                    raise NoPeers
            ti = t.torrent_file()
            fs, found = ti.files(), {}
            for k in range(fs.num_files()):
                name = os.path.basename(fs.file_path(k).replace('\\', '/'))
                if name not in found and want.get(name) == fs.file_size(k):
                    found[name] = k
            if not found:
                raise NoPeers
            if len(found) < fs.num_files():
                # start again with the choice made: what came before it would lie among the files as a leftover
                people = {x.ip for x in t.get_peer_info()}
                with self.lock:
                    self.handles[h] = t
                    self._close(h)
                    shutil.rmtree(folder, ignore_errors=True)
                    os.makedirs(folder)
                    q = lt.add_torrent_params()
                    q.ti, q.save_path, q.flags = ti, folder, p.flags
                    q.file_priorities = [4 if k in found.values() else 0 for k in range(fs.num_files())]
                    q.trackers = p.trackers
                    t = self.session.add_torrent(q)
                for x in people:
                    t.connect_peer(x)
            total, best, moved = sum(want[n] for n in found), 0, time.time()
            while True:
                have = t.file_progress()
                done, s = sum(have[k] for k in found.values()), t.status()
                progress(done, s.download_payload_rate, s.num_peers)
                if s.errc.value():
                    raise OSError(s.errc.message())
                if done >= total:
                    break
                if done > best:
                    best, moved = done, time.time()
                if time.time() - moved > wait * 2:
                    raise NoPeers
                self._pause(t, stop)
            torrent = lt.bencode({b'info': lt.bdecode(ti.info_section())})
            t.flush_cache()
            time.sleep(1)
            return {n: os.path.join(folder, fs.file_path(k)) for n, k in found.items()}, torrent, found, os.path.join(folder, f'.{h.lower()}.parts')
        finally:
            with self.lock:
                self.handles[h] = t
                self._close(h)
                if shared:
                    self._open(h)

    def _pause(self, t, stop, seconds=.5):
        if stop():
            raise InterruptedError
        if t.status().num_peers == 0:
            self._call(t)
        time.sleep(seconds)

    # ---------- what is going on ----------
    def view(self):
        """Totals and one row per book."""
        now = time.time()
        for a in self.session.pop_alerts():
            if isinstance(a, lt.listen_failed_alert):
                self.listen_error = a.error.message() if hasattr(a, 'error') else str(a)
            elif isinstance(a, lt.listen_succeeded_alert):
                self.listen_error = None
            elif isinstance(a, lt.tracker_reply_alert):
                self.tracker_ok = now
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
            for b in index.get(h, []):
                rows[int(b)] = dict(state=state, up=s.upload_payload_rate, uploaded=s.total_payload_upload, peers=s.num_peers, hash=h)
        total.update(listen_error=self.listen_error, port=self.session.listen_port(), tracker=int(self.tracker_ok))
        return rows, total

    def hashes(self):
        with self.lock:
            return {int(b): h for h, books in self.index.items() for b in books}
