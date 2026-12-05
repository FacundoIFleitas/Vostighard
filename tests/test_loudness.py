import math
import struct
import wave

from core import loudness
from core.importer import import_library
from player.analyzer import LoudnessAnalyzer


def write_tone(path, amplitude, seconds=4, rate=44100):
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = b"".join(struct.pack("<h", int(amplitude * 32767 * math.sin(2 * math.pi * 1000 * n / rate)))
                      for n in range(rate * seconds))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames)


def test_gain_reaches_reference_without_clipping():
    assert loudness.gain(-10.0, 0.5) == -8.0
    assert loudness.gain(-30.0, 0.5) == round(-20 * math.log10(0.5), 2)   # boost limited by the peak
    assert loudness.gain(-60.0, 0.001) == loudness.MAX_BOOST
    assert loudness.gain(None, 1.0) is None and loudness.gain(float("-inf"), 1.0) is None
    assert loudness.gain(-11.5, 27.5) == -6.5        # a broken peak never forces a bigger cut
    assert loudness.gain(-20.0, 1.04) == 0.0         # already clipping: no boost


def test_measures_in_background_and_album_gain_averages_energy(con, tmp_path):
    root = tmp_path / "Musica"
    write_tone(root / "Artista" / "[2000] Disco" / "01 - Fuerte.wav", 0.5)
    write_tone(root / "Artista" / "[2000] Disco" / "02 - Suave.wav", 0.25)
    import_library(con, root)
    db = con.execute("PRAGMA database_list").fetchone()["file"]
    assert len(loudness.pending(con)) == 2

    analyzer = LoudnessAnalyzer(db)
    progress = []
    analyzer.progress.connect(lambda done, total: progress.append((done, total)))
    analyzer.run()   # synchronously, on this thread

    assert progress[-1] == (2, 2) and loudness.pending(con) == []
    loud, soft = (con.execute("SELECT l.lufs, l.peak FROM loudness l JOIN tracks t ON t.id = l.track_id "
                              "WHERE t.title = ?", (title,)).fetchone() for title in ("01 - Fuerte", "02 - Suave"))
    assert abs((loud["lufs"] - soft["lufs"]) - 6.02) < 0.3
    assert abs(loud["peak"] - 0.5) < 0.01

    album = con.execute("SELECT id FROM albums").fetchone()["id"]
    track = con.execute("SELECT id FROM tracks WHERE title = '02 - Suave'").fetchone()["id"]
    album_gain = loudness.album_gain(con, album)
    assert loudness.gain_for(con, {"id": track, "album_id": album}, "track") > album_gain
    assert loudness.gain_for(con, {"id": track, "album_id": album}, "off") is None

    con.execute("UPDATE tracks SET mtime = mtime + 1 WHERE id = ?", (track,))
    assert [row["id"] for row in loudness.pending(con)] == [track]


def test_a_broken_file_does_not_spoil_the_next_measurement(tmp_path):
    from player.analyzer import _new_player, measure
    good, broken = tmp_path / "bueno.wav", tmp_path / "roto.mp3"
    write_tone(good, 0.5)
    broken.write_bytes(b"ID3" + bytes(5000))
    state = {"failed": set()}
    player = _new_player(state)
    try:
        results = [measure(player, str(path), state) for path in (good, broken, good, broken, broken, good)]
    finally:
        player.terminate()
    assert results[1] is None and results[3] is None and results[4] is None
    assert all(r is not None and abs(r[0] + 9.03) < 0.1 for r in (results[0], results[2], results[5]))
