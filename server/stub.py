"""A stand-in for a book that is not downloaded yet, an m4b of the same length written without ffmpeg.

Audiobookshelf only shows a book that has an audio file. Until the real audio is there, this one
says what is going on and is silent between the announcements (about 0.55 MB per hour).
"""
import os
import re
import struct

STUB = 'stub.m4b'
RATE = 12000
SILENCE = bytes.fromhex('01182007')  # one AAC-LC mono frame of silence, 1024 samples
VOICE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'voice')
# when the words are said, in seconds: more often at first, then every ten minutes for those who come back to the middle
TIMES = (0, 30, 90, 240)
EVERY = 600


def voices():
    """The languages there are words in"""
    return sorted({re.match(r'[\w-]+(?=-(?:wait|ask)\.aac$)', f)[0] for f in os.listdir(VOICE) if f.endswith('.aac')})


def words(name):
    """Frames of a recording, without the ADTS headers"""
    with open(os.path.join(VOICE, name + '.aac'), 'rb') as f:
        data = f.read()
    out, at = [], 0
    while at + 7 <= len(data):
        if data[at] != 0xff or data[at + 1] & 0xf6 != 0xf0 or data[at + 2] >> 2 & 15 != 9:
            raise ValueError(f'{name}: not AAC of {RATE} Hz')
        size = (data[at + 3] & 3) << 11 | data[at + 4] << 3 | data[at + 5] >> 5
        out.append(data[at + (7 if data[at + 1] & 1 else 9):at + size])
        at += size
    return out


def _box(kind, *parts):
    body = b''.join(parts)
    return struct.pack('>I4s', len(body) + 8, kind) + body


def _full(kind, *parts):
    return _box(kind, b'\0\0\0\0', *parts)


def write_stub(path, seconds, voice=None):
    """voice: what to say, the name of a recording like ru-wait; without it the file is silent"""
    n = max(1, round(max(1, seconds) * RATE / 1024))
    length = n * 1024
    frames = words(voice) if voice else []
    said, sizes = b''.join(frames), b''.join(struct.pack('>I', len(x)) for x in frames)
    table, sound, at = [], [], 0  # sizes of the frames and the frames themselves

    def quiet(until):
        table.append(struct.pack('>I', len(SILENCE)) * (until - at))
        sound.append(SILENCE * (until - at))
    k = 0
    while frames:
        start = round((TIMES[k] if k < len(TIMES) else EVERY * (k - len(TIMES) + 1)) * RATE / 1024)
        if start + len(frames) > n:
            break
        quiet(start)
        table.append(sizes)
        sound.append(said)
        at, k = start + len(frames), k + 1
    quiet(n)
    table, sound = b''.join(table), b''.join(sound)
    matrix = struct.pack('>9I', 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)
    esds = _box(b'esds', _esds())
    mp4a = _box(b'mp4a', b'\0' * 6, struct.pack('>H', 1), b'\0' * 8, struct.pack('>HHHHI', 1, 16, 0, 0, RATE << 16), esds)

    # one chunk is about ten seconds, so that a player that starts in the middle need not read from the beginning
    per = 120
    full, rest = divmod(n, per)
    chunks = [x[0] for x in struct.iter_unpack('>I', table)]
    offsets, total = [], 0
    for i in range(0, n, per):
        offsets.append(total)
        total += sum(chunks[i:i + per])

    def moov(offset):
        runs = [(1, per)] * bool(full) + [(full + 1, rest)] * bool(rest)
        stbl = _box(b'stbl',
                    _full(b'stsd', struct.pack('>I', 1), mp4a),
                    _full(b'stts', struct.pack('>III', 1, n, 1024)),
                    _full(b'stsc', struct.pack('>I', len(runs)), *(struct.pack('>III', first, count, 1) for first, count in runs)),
                    _full(b'stsz', struct.pack('>II', 0, n), table),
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
    offset = len(ftyp) + len(moov(0)) + 8
    with open(path, 'wb') as f:
        f.write(ftyp + moov(offset) + struct.pack('>I4s', len(sound) + 8, b'mdat') + sound)


def _esds():
    asc = struct.pack('>H', 2 << 11 | 9 << 7 | 1 << 3)  # AAC-LC, 12000 Hz, mono
    dsi = b'\x05' + bytes([len(asc)]) + asc
    dcd = b'\x04' + bytes([13 + len(dsi)]) + b'\x40\x15\0\0\0' + struct.pack('>II', 24000, 2000) + dsi
    es = b'\x03' + bytes([3 + len(dcd) + 3]) + b'\0\1\0' + dcd + b'\x06\1\2'
    return b'\0\0\0\0' + es
