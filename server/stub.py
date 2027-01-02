"""A stand-in for a book that is not downloaded yet, an m4b of the same length written without ffmpeg.

Audiobookshelf measures the length of a book by its audio file, there is no other place to tell it. Until the real
audio is there, this one says what is going on and is silent between the announcements. The sound is FLAC: four seconds
of silence are one honest frame of seventeen bytes, so ten hours take about half a megabyte, nearly all of it words.
"""
import bisect
import os
import re
import struct
import threading

STUB = 'stub.m4b'
KIND = '2'  # of the file; stand-ins of another kind are written anew
RATE = 12000
BLOCK = 4 * RATE  # samples in a frame of silence
VOICE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'voice')
# when the words are said, in seconds: at the start, a little later, then every hour for those who come back to the middle
TIMES = (0, 30)
EVERY = 3600


def _table(bits, poly):
    out = []
    for n in range(256):
        c = n << bits - 8
        for _ in range(8):
            c = (c << 1 ^ poly if c >> bits - 1 else c << 1) & (1 << bits) - 1
        out.append(c)
    return out


CRC8, CRC16 = _table(8, 0x07), _table(16, 0x8005)


def crc8(b):
    c = 0
    for x in b:
        c = CRC8[c ^ x]
    return c


def crc16(b):
    c = 0
    for x in b:
        c = (c << 8 & 0xffff) ^ CRC16[c >> 8 ^ x]
    return c


def _number(n):
    """As UTF-8 does it, but up to 36 bits"""
    if n < 0x80:
        return bytes([n])
    size = next(k for k in range(2, 8) if n < 1 << 5 * k + 1)
    return bytes([(0xff00 >> size & 0xff) | n >> 6 * (size - 1)] + [0x80 | n >> 6 * k & 0x3f for k in range(size - 2, -1, -1)])


def _frame(at, kind, rest, body):
    """at: number of its first sample. kind, rest: the parts of the header before and after that number"""
    head = b'\xff\xf9' + kind + _number(at) + rest
    head += bytes([crc8(head)])
    return head + body + struct.pack('>H', crc16(head + body))


def _silence(at, n):
    # the size follows in 16 bits, the rate is the one of the file, mono, 16 bits; the body: a constant, 0
    return _frame(at, b'\x70\x08', struct.pack('>H', n - 1), b'\0\0\0')


def voices():
    """The languages there are words in"""
    return sorted({re.match(r'[\w-]+(?=-(?:wait|ask)\.flac$)', f)[0] for f in os.listdir(VOICE) if f.endswith('.flac')})


def words(name):
    """Frames of a recording: [(samples, two bytes of the header, what follows the number there, body)]"""
    with open(os.path.join(VOICE, name + '.flac'), 'rb') as f:
        data = f.read()
    at, last = 4, False
    while not last:
        last, size = data[at] >> 7, int.from_bytes(data[at + 1:at + 4], 'big')
        if data[at] & 127 == 0:
            info = data[at + 4:at + 4 + size]
        at += 4 + size
    if int.from_bytes(info[10:13], 'big') >> 4 != RATE or info[12] >> 1 & 7 or (info[12] & 1) << 4 | info[13] >> 4 != 15:
        raise ValueError(f'{name}: not FLAC of {RATE} Hz, mono, 16 bits')
    whole, heads = int.from_bytes(info[0:2], 'big'), []
    while True:  # a frame does not know its own length: the next one is where its header would fit
        number = b'\xff\xf8' + data[at + 2:at + 4] + _number(len(heads))
        if data[at:at + len(number)] != number:
            raise ValueError(f'{name}: not a fixed size of frames')
        size, rate = data[at + 2] >> 4, data[at + 2] & 15
        tail = {6: 1, 7: 2}.get(size, 0) + {12: 1, 13: 2, 14: 2}.get(rate, 0)
        end = at + len(number) + tail
        extra = data[at + len(number):end]
        n = extra[0] + 1 if size == 6 else int.from_bytes(extra[:2], 'big') + 1 if size == 7 else whole
        heads.append([n, data[at + 2:at + 4], extra, end + 1])
        sync = b'\xff\xf8'
        nxt = end
        while (nxt := data.find(sync, nxt + 1)) > 0:
            k = _number(len(heads))
            if data[nxt + 4:nxt + 4 + len(k)] == k and crc16(data[at:nxt - 2]) == int.from_bytes(data[nxt - 2:nxt], 'big'):
                break
        stop = (nxt if nxt > 0 else len(data)) - 2
        heads[-1][3] = data[end + 1:stop]
        if nxt < 0:
            return [tuple(x) for x in heads]
        at = nxt


class Track:
    """The sound of the longest book so far. That of a shorter one is its beginning, so it is made once."""

    def __init__(self, voice):
        self.words = words(voice) if voice else []
        self.length = sum(x[0] for x in self.words)
        self.data, self.sizes, self.blocks, self.ends, self.offsets, self.said = bytearray(), [], [], [0], [0], []
        self.times = 0
        self.lock = threading.Lock()

    def add(self, n, frame):
        self.data += frame
        self.sizes.append(len(frame))
        self.blocks.append(n)
        self.ends.append(self.ends[-1] + n)
        self.offsets.append(len(self.data))

    def reach(self, n):
        while self.ends[-1] < n:
            start = (TIMES[self.times] if self.times < len(TIMES) else EVERY * (self.times - len(TIMES) + 1)) * RATE
            while (at := self.ends[-1]) < start:
                size = min(BLOCK, start - at)
                self.add(size, _silence(at, size))
            self.said.append(len(self.sizes))
            for size, kind, rest, body in self.words:
                self.add(size, _frame(self.ends[-1], kind, rest, body))
            self.times += 1

    def cut(self, n):
        """(sizes of the frames, samples in them, the frames) for n samples"""
        with self.lock:
            self.reach(n)
            k = bisect.bisect_right(self.ends, n) - 1
            a = bisect.bisect_right(self.said, k) - 1
            if a >= 0 and self.said[a] <= k < self.said[a] + len(self.words):  # the words would be cut off: better none
                k = self.said[a]
            if k and 0 < n - self.ends[k] < 16:  # no frame is shorter
                k -= 1
            sizes, blocks, at, tail = self.sizes[:k], self.blocks[:k], self.ends[k], []
            data = bytes(memoryview(self.data)[:self.offsets[k]])
        while at < n:
            size = n - at if n - at <= BLOCK + 16 else BLOCK
            tail.append(_silence(at, size))
            sizes.append(len(tail[-1]))
            blocks.append(size)
            at += size
        return sizes, blocks, data + b''.join(tail)


TRACKS, TRACKS_LOCK = {}, threading.Lock()


def _box(kind, *parts):
    body = b''.join(parts)
    return struct.pack('>I4s', len(body) + 8, kind) + body


def _full(kind, *parts):
    return _box(kind, b'\0\0\0\0', *parts)


def is_ours(path, voice=None):
    """Is this stand-in of today's kind, with these words"""
    try:
        with open(path, 'rb') as f:
            return f.read(128).find(_mark(voice)) > 0
    except OSError:
        return False


def _mark(voice):
    return _box(b'free', f'{KIND} {voice or ""}'.encode())


def write_stub(path, seconds, voice=None):
    """voice: what to say, the name of a recording like ru-wait; without it the file is silent"""
    length = max(16, round(max(1, seconds) * RATE))
    with TRACKS_LOCK:
        track = TRACKS.get(voice) or TRACKS.setdefault(voice, Track(voice))
    sizes, blocks, sound = track.cut(length)
    matrix = struct.pack('>9I', 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)
    info = struct.pack('>HH', min(blocks), max(blocks)) + b'\0' * 6 + (RATE << 44 | 15 << 36 | length).to_bytes(8, 'big') + b'\0' * 16
    flac = _box(b'fLaC', b'\0' * 6, struct.pack('>H', 1), b'\0' * 8, struct.pack('>HHHHI', 1, 16, 0, 0, RATE << 16),
                _full(b'dfLa', b'\x80' + len(info).to_bytes(3, 'big') + info))
    runs = []  # [how many frames in a row, of how many samples]
    for n in blocks:
        if runs and runs[-1][1] == n:
            runs[-1][0] += 1
        else:
            runs.append([1, n])

    # a chunk is a few frames, so that a player that starts in the middle need not read from the beginning
    per, n = 8, len(sizes)
    full, rest = divmod(n, per)
    offsets, total = [], 0
    for i in range(0, n, per):
        offsets.append(total)
        total += sum(sizes[i:i + per])

    def moov(offset):
        groups = [(1, per)] * bool(full) + [(full + 1, rest)] * bool(rest)
        stbl = _box(b'stbl',
                    _full(b'stsd', struct.pack('>I', 1), flac),
                    _full(b'stts', struct.pack('>I', len(runs)), *(struct.pack('>II', *x) for x in runs)),
                    _full(b'stsc', struct.pack('>I', len(groups)), *(struct.pack('>III', first, count, 1) for first, count in groups)),
                    _full(b'stsz', struct.pack(f'>II{n}I', 0, n, *sizes)),
                    _full(b'stco', struct.pack('>I', len(offsets)), *(struct.pack('>I', offset + x) for x in offsets)))
        dinf = _box(b'dinf', _full(b'dref', struct.pack('>I', 1), _box(b'url ', b'\0\0\0\1')))
        minf = _box(b'minf', _full(b'smhd', b'\0' * 4), dinf, stbl)
        mdia = _box(b'mdia',
                    _full(b'mdhd', struct.pack('>IIIIHH', 0, 0, RATE, length, 0x55C4, 0)),
                    _full(b'hdlr', b'\0' * 4, b'soun', b'\0' * 12, b'Audio\0'), minf)
        ms = length * 1000 // RATE
        tkhd = _box(b'tkhd', b'\0\0\0\7', struct.pack('>IIIII', 0, 0, 1, 0, ms), b'\0' * 8,
                    struct.pack('>HHHH', 0, 0, 0x100, 0), matrix, struct.pack('>II', 0, 0))
        mvhd = _full(b'mvhd', struct.pack('>IIII', 0, 0, 1000, ms), struct.pack('>IH', 0x10000, 0x100), b'\0' * 10,
                     matrix, b'\0' * 24, struct.pack('>I', 2))
        return _box(b'moov', mvhd, _box(b'trak', tkhd, mdia))

    ftyp = _box(b'ftyp', b'M4B \0\0\2\0M4B isomiso2')
    ftyp += _mark(voice)
    offset = len(ftyp) + len(moov(0)) + 8
    with open(path, 'wb') as f:
        f.write(ftyp + moov(offset) + struct.pack('>I4s', len(sound) + 8, b'mdat') + sound)
