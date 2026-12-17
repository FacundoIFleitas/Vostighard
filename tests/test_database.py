import sqlite3

from core.backup import backup_file, restore
from core.database import connect


def test_a_long_read_and_a_write_do_not_block_each_other(tmp_path):
    db = tmp_path / "v.db"
    connect(db).close()
    # the phone server streaming a song: a read statement left open for minutes
    reader = sqlite3.connect(db)
    reading = reader.execute("SELECT name FROM sqlite_master")
    reading.fetchone()   # more rows left: the read stays open
    writer = sqlite3.connect(db, timeout=0.5)
    writer.execute("INSERT INTO artists (name, path) VALUES ('Almendra', '/m/Almendra')")
    writer.commit()   # without WAL: "database is locked"
    # a write still open does not keep new readers out either
    writer.execute("INSERT INTO artists (name, path) VALUES ('Pappo', '/m/Pappo')")
    other = sqlite3.connect(db, timeout=0.5)
    assert other.execute("SELECT count(*) FROM artists").fetchone()[0] == 1
    writer.commit()
    assert other.execute("SELECT count(*) FROM artists").fetchone()[0] == 2
    assert reading.fetchone() is not None


def test_restoring_a_backup_replaces_what_the_wal_had(tmp_path):
    db = tmp_path / "v.db"
    con = connect(db)
    con.execute("INSERT INTO artists (name, path) VALUES ('Almendra', '/m/Almendra')")
    con.commit()
    copy = backup_file(db, tmp_path / "backups")
    con.execute("INSERT INTO artists (name, path) VALUES ('Pappo', '/m/Pappo')")
    con.commit()   # stays in the WAL while this connection is open
    con.close()
    restore(copy, db)
    names = [r[0] for r in connect(db).execute("SELECT name FROM artists")]
    assert names == ["Almendra"]
