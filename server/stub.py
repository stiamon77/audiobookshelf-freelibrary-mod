"""Silent m4b of any length, written without ffmpeg.

Audiobookshelf only shows a book that has an audio file. Until the real audio is
downloaded, a silent file of the same length stands in for it (about 0.11 MB per hour).
"""
import struct

RATE = 8000
FRAME = bytes.fromhex('01182007')  # one AAC-LC mono frame of silence, 1024 samples


def _box(kind, *parts):
    body = b''.join(parts)
    return struct.pack('>I4s', len(body) + 8, kind) + body


def _full(kind, *parts):
    return _box(kind, b'\0\0\0\0', *parts)


def write_stub(path, seconds):
    n = max(1, round(max(1, seconds) * RATE / 1024))
    length = n * 1024
    matrix = struct.pack('>9I', 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)
    esds = _box(b'esds', _esds())
    mp4a = _box(b'mp4a', b'\0' * 6, struct.pack('>H', 1), b'\0' * 8, struct.pack('>HHHHI', 1, 16, 0, 0, RATE << 16), esds)

    def moov(offset):
        stbl = _box(b'stbl',
                    _full(b'stsd', struct.pack('>I', 1), mp4a),
                    _full(b'stts', struct.pack('>III', 1, n, 1024)),
                    _full(b'stsc', struct.pack('>IIII', 1, 1, n, 1)),
                    _full(b'stsz', struct.pack('>II', len(FRAME), n)),
                    _full(b'stco', struct.pack('>II', 1, offset)))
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
        f.write(ftyp + moov(offset) + struct.pack('>I4s', n * len(FRAME) + 8, b'mdat'))
        block = FRAME * 65536
        left = n * len(FRAME)
        while left > 0:
            f.write(block[:left])
            left -= len(block)


def _esds():
    asc = bytes.fromhex('1588')  # AAC-LC, 8000 Hz, mono
    dsi = b'\x05' + bytes([len(asc)]) + asc
    dcd = b'\x04' + bytes([13 + len(dsi)]) + b'\x40\x15\0\0\0' + struct.pack('>II', 8000, 250) + dsi
    es = b'\x03' + bytes([3 + len(dcd) + 3]) + b'\0\1\0' + dcd + b'\x06\1\2'
    return b'\0\0\0\0' + es
