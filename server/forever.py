"""A link that never changes: magnet:?xs=urn:btpk:<public key>&s=<name> (BEP 46).

In the DHT of BitTorrent lies a small signed record: "the newest version is the torrent with this hash". Only the owner of the key can change it.
This is a client that asks and leaves: a few dozen small requests, it does not become a part of the network and answers nobody, and the hashes
of books never go there. The requests are readable for the provider, so it sees that this record was asked for.
"""
import hashlib
import ipaddress
import json
import logging
import os
import re
import secrets
import select
import socket
import subprocess
import tempfile
import time
import urllib.parse

log = logging.getLogger('forever')
ROUTERS = [('router.bittorrent.com', 6881), ('dht.libtorrent.org', 25401), ('router.utorrent.com', 6881), ('dht.transmissionbt.com', 6881)]
DER = bytes.fromhex('302a300506032b6570032100')  # what stands before 32 bytes of an Ed25519 key
CLOSE, AT_ONCE, WAIT = 8, 8, 2.0


class NoRecord(Exception):
    """answered: how many nodes were heard; 0: the network is out of reach"""
    def __init__(self, answered):
        super().__init__(f'{answered} nodes answered')
        self.answered = answered


# ---------- bencode ----------
def pack(x):
    if isinstance(x, int):
        return b'i%de' % x
    if isinstance(x, bytes):
        return b'%d:' % len(x) + x
    if isinstance(x, list):
        return b'l' + b''.join(map(pack, x)) + b'e'
    return b'd' + b''.join(pack(k) + pack(x[k]) for k in sorted(x)) + b'e'


def unpack(b):
    def one(n, deep):
        if deep > 20:
            raise ValueError('too deep')
        c = b[n:n + 1]
        if c == b'i':
            e = b.index(b'e', n)
            return int(b[n + 1:e]), e + 1
        if c in (b'l', b'd'):
            out, n = [], n + 1
            while b[n:n + 1] != b'e':
                v, n = one(n, deep + 1)
                out.append(v)
            return (out if c == b'l' else dict(zip(out[::2], out[1::2]))), n + 1
        e = b.index(b':', n)
        size = int(b[n:e])
        if size < 0 or e + 1 + size > len(b):
            raise ValueError('cut')
        return b[e + 1:e + 1 + size], e + 1 + size
    return one(0, 0)[0]


# ---------- the link and the signature ----------
def parse(link):
    """(key, salt) or None"""
    u = urllib.parse.urlsplit(link.strip())
    q = urllib.parse.parse_qs(u.query)
    m = next((m for x in q.get('xs', []) if (m := re.fullmatch(r'urn:btpk:([0-9a-fA-F]{64})', x))), None) if u.scheme == 'magnet' else None
    if not m:
        return None
    s = (q.get('s') or [''])[0]
    if not re.fullmatch(r'(?:[0-9a-fA-F]{2}){0,64}', s):
        return None
    return bytes.fromhex(m[1]), bytes.fromhex(s)


def link(key, salt, name=''):
    return f'magnet:?xs=urn:btpk:{key.hex()}&s={salt.hex()}' + (f'&dn={urllib.parse.quote(name)}' if name else '')


def signed(salt, seq, v):
    return (b'4:salt' + pack(salt) if salt else b'') + b'3:seq' + pack(seq) + b'1:v' + pack(v)


def openssl(*args, **files):
    with tempfile.TemporaryDirectory() as d:
        for n, b in files.items():
            with open(os.path.join(d, n), 'wb') as f:
                f.write(b)
        r = subprocess.run(['openssl', *(a.replace('@', d + '/') if a.startswith('@') else a for a in args)], capture_output=True)
        return r.returncode == 0, r.stdout


def verify(key, data, sig):
    return len(sig) == 64 and openssl('pkeyutl', '-verify', '-pubin', '-keyform', 'DER', '-inkey', '@key', '-rawin', '-in', '@data', '-sigfile', '@sig', key=DER + key, data=data, sig=sig)[0]


def record(private, salt, seq, h):
    """A record signed with the private key (a file)."""
    v = {b'ih': bytes.fromhex(h)}
    public = subprocess.run(['openssl', 'pkey', '-in', private, '-pubout', '-outform', 'DER'], check=True, capture_output=True).stdout[-32:]
    ok, sig = openssl('pkeyutl', '-sign', '-inkey', private, '-rawin', '-in', '@data', data=signed(salt, seq, v))
    if not ok or len(sig) != 64:
        raise OSError('openssl could not sign')
    return dict(k=public, seq=seq, sig=sig, v=v)


# ---------- the network ----------
class Net:
    def __init__(self, routers=None, interface='', memory=None):
        """memory: a file with nodes that answered last time, so that the well-known ones are not needed every time"""
        self.routers, self.memory, self.plain = routers or ROUTERS, memory, bool(routers)  # given explicitly, for tests
        self.id = secrets.token_bytes(20)
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            if interface:  # never past the tunnel
                try:
                    self.s.bind((str(ipaddress.IPv4Address(interface)), 0))
                except ValueError:
                    self.s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, interface.encode())
        except OSError:
            self.s.close()
            raise
        self.s.setblocking(False)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.s.close()

    def good(self, a):
        return a[1] > 0 and (self.plain or ipaddress.IPv4Address(a[0]).is_global)

    def known(self):
        out = []
        try:
            out = [(str(a), int(p)) for a, p in json.load(open(self.memory, encoding='utf-8'))] if self.memory else []
        except (OSError, ValueError, TypeError):
            pass
        for host, port in self.routers:
            try:
                out.append((socket.gethostbyname(host), port))
            except OSError:
                continue
        return [a for a in dict.fromkeys(out) if self.good(a)]

    def talk(self, queries):
        """[(address, name, arguments)] -> yields (address, answer) while they come, not longer than WAIT"""
        wait = {}
        for a, name, args in queries:
            t = secrets.token_bytes(4)
            try:
                self.s.sendto(pack({b't': t, b'y': b'q', b'q': name, b'ro': 1, b'a': {b'id': self.id, **args}}), a)
                wait[t] = a
            except OSError:
                pass
        end = time.time() + WAIT
        while wait and (left := end - time.time()) > 0:
            if not select.select([self.s], [], [], left)[0]:
                break
            try:
                b, a = self.s.recvfrom(4096)
                x = unpack(b)
                t = x.get(b't')
                if wait.get(t) != a:
                    continue
                del wait[t]
                if x.get(b'y') == b'r' and isinstance(x.get(b'r'), dict):
                    yield a, x[b'r']
            except (OSError, ValueError, AttributeError, TypeError, IndexError):
                continue

    def look(self, key, salt, seconds=25):
        """Go to the nodes nearest to the record. Returns (the newest true record or None, the nearest that gave a pass for writing, how many answered)."""
        target = hashlib.sha1(key + salt).digest()
        far = lambda i: int.from_bytes(i, 'big') ^ int.from_bytes(target, 'big')  # noqa: E731
        nodes, asked, near, best, end = {a: None for a in self.known()}, set(), {}, None, time.time() + seconds
        heard = set()
        while time.time() < end:
            line = sorted((a for a in nodes if nodes[a] is None or far(nodes[a]) in sorted(far(i) for i in nodes.values() if i)[:CLOSE * 3]), key=lambda a: far(nodes[a]) if nodes[a] else 0)
            top = sorted(near, key=lambda a: far(near[a][0]))[:CLOSE]
            limit = far(near[top[-1]][0]) if len(top) == CLOSE else None
            ask = [a for a in line if a not in asked and (limit is None or nodes[a] and far(nodes[a]) < limit)][:AT_ONCE]
            if not ask:
                break
            asked.update(ask)
            for a, r in self.talk([(a, b'get', {b'target': target}) for a in ask]):
                heard.add(a)
                i, token, more = r.get(b'id'), r.get(b'token'), r.get(b'nodes', b'')
                v, seq, sig = r.get(b'v'), r.get(b'seq'), r.get(b'sig')
                true = r.get(b'k') == key and isinstance(seq, int) and isinstance(sig, bytes) and isinstance(v, dict) and len(v.get(b'ih', b'')) == 20 and verify(key, signed(salt, seq, v), sig)
                if true and (not best or seq > best['seq']):
                    best = dict(k=key, seq=seq, sig=sig, v=v)
                if isinstance(i, bytes) and len(i) == 20 and isinstance(token, bytes):
                    near[a] = i, token, seq if true else -1
                    nodes[a] = i
                for n in range(0, len(more) - 25, 26) if isinstance(more, bytes) else ():
                    b = socket.inet_ntoa(more[n + 20:n + 24]), int.from_bytes(more[n + 24:n + 26], 'big')
                    if self.good(b) and b not in nodes:
                        nodes[b] = more[n:n + 20]
        top = sorted(near, key=lambda a: far(near[a][0]))[:CLOSE]
        if self.memory and heard:
            with open(self.memory + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(sorted(heard)[:60], f)
            os.replace(self.memory + '.tmp', self.memory)
        return best, [(a, *near[a][1:]) for a in top], len(heard)

    def put(self, rec, salt, near):
        """Leave the record with the nearest nodes. How many have taken it."""
        args = {b'k': rec['k'], b'seq': rec['seq'], b'sig': rec['sig'], b'v': rec['v'], **({b'salt': salt} if salt else {})}
        return sum(1 for _ in self.talk([(a, b'put', {**args, b'token': token}) for a, token, _ in near]))

    def get(self, key, salt):
        """The newest record. A node that has forgotten it, or has an older one, gets it again: so it lives while the owner is away."""
        best, near, heard = self.look(key, salt)
        if not best:
            raise NoRecord(heard)
        if old := [x for x in near if x[2] < best['seq']]:
            self.put(best, salt, old)
        return best

    def publish(self, rec, salt):
        """How many nodes hold the record now."""
        best, near, heard = self.look(rec['k'], salt)
        if not near:
            raise NoRecord(heard)
        if best and best['seq'] > rec['seq']:
            raise ValueError(best['seq'])  # somebody with the same key has published a newer one
        return self.put(rec, salt, near)
