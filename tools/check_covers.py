"""Lists where each artist image comes from: artist folder, album, embedded, or nothing.

Usage: python -m tools.check_covers
"""
from collections import Counter
from pathlib import Path

from core.covers import artist_image
from core.database import connect

con = connect()
count = Counter()
for a in con.execute("SELECT name, path FROM artists ORDER BY name"):
    r = artist_image(a["path"])
    if r is None:
        source, detail = "NADA", ""
    elif isinstance(r, bytes):
        source, detail = "incrustada", f"{len(r) // 1024} KB"
    elif Path(r).parent == Path(a["path"]):
        source, detail = "artista", r.name
    else:
        source, detail = "album", r.name
    count[source] += 1
    print(f"{a['name']:45} {source:11} {detail}")

print()
print(dict(count))
