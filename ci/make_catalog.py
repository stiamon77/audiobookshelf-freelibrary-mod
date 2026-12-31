#!/usr/bin/env python3
"""A tiny catalog for the checks: two invented books, no network needed. The files that check.py shares go to a folder beside it."""
import pathlib
import shutil
import sqlite3
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / 'server'))
import libtorrent as lt  # noqa: E402
from catalog import NEEDED  # noqa: E402
from p2p import info_hash, make_torrent  # noqa: E402
from stub import write_stub  # noqa: E402
from texts import write_note  # noqa: E402

path = pathlib.Path(sys.argv[1])
path.unlink(missing_ok=True)
db = sqlite3.connect(path)
for table, columns in NEEDED.items():
    db.execute(f"create table {table} ({', '.join(c + (' integer primary key' if c == 'id' else '') for c in columns.split())})")
db.executemany('insert into meta values (?,?)', [('format', '1'), ('source_id', 'check'), ('name', 'Check'), ('version', '1')])
db.execute("insert into langs values (1,'English','EN')")
db.executemany('insert into genres values (?,?,?)', [(1, None, 'Tales'), (2, 1, 'Short tales'), (3, None, 'Poems')])
db.execute("insert into people values (1,'Ann','Author')")
for i, (title, genre) in enumerate([('First check book', 2), ('Second check book', 3)], 1):
    db.execute('insert into books values (?,?,null,1900,null)', (i, title))
    db.execute("insert into editions values (?,?,'audio',?,64,1)", (i, i, 600 * i))
    db.execute('insert into book_people (book_id,person_id,role_id) values (?,1,1)', (i,))
    db.execute('insert into book_genres (book_id,genre_id) values (?,?)', (i, genre))
# a text of the first book, an edition with a link of its own. Nobody has the sound of the first book, check.py has that of the second
db.execute("insert into editions values (3,1,'text',null,null,1)")
seed = pathlib.Path(str(path) + '.seed')
shutil.rmtree(seed, ignore_errors=True)
for i in ('2', '3'):
    (seed / i).mkdir(parents=True)
write_stub(str(seed / '2/001.m4b'), 1200, 'en-ask')
write_note(str(seed / '3/book.epub'), 'First check book', 'Ann Author', 'en', 'Once upon a time.')
db.execute("insert into book_resources (edition_id,source_name,external_id,out_api) values (1,'magnet_internal','x','magnet:?xt=urn:btih:" + 'A' * 40 + "')")
for i, name in ((2, '001.m4b'), (3, 'book.epub')):
    size = (seed / str(i) / name).stat().st_size
    torrent = make_torrent(str(seed), str(i), [(name, size)])
    (seed / f'{i}.torrent').write_bytes(torrent)
    link = 'magnet:?xt=urn:btih:' + info_hash(lt.torrent_info(lt.bdecode(torrent)))
    db.execute("insert into book_resources (edition_id,source_name,external_id,out_api) values (?,'magnet_internal',?,?)", (i, link[-40:], link))
    db.execute('insert into files (edition_id,file_path,sort_order,file_size_bytes) values (?,?,1,?)', (i, f'0{i}/{i}/{name}', size))
db.executemany('insert into series values (?,?)', [(1, 'Outer check series'), (2, 'Inner check series')])
db.executemany('insert into series_items values (?,?,?,?,?,?)', [(1, 1, None, 2, 1, None), (2, 2, 2, None, 1, '1')])
db.commit()
