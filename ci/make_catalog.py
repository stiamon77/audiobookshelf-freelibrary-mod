#!/usr/bin/env python3
"""A tiny catalog for the checks: two invented books, no network needed."""
import pathlib
import sqlite3
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / 'server'))
from catalog import NEEDED  # noqa: E402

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
db.executemany('insert into series values (?,?)', [(1, 'Outer check series'), (2, 'Inner check series')])
db.executemany('insert into series_items values (?,?,?,?,?,?)', [(1, 1, None, 2, 1, None), (2, 2, 2, None, 1, '1')])
db.commit()
