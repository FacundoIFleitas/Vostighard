"""Window tests with real (generated) audio, no sound, no D-Bus, isolated settings."""
import math
import os
import struct
import sys
import time
import wave

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QSettings, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QDragMoveEvent, QDropEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox  # noqa: E402

from core import collection as col  # noqa: E402
from core.database import connect  # noqa: E402
from core.importer import import_library  # noqa: E402
import ui.player_bar  # noqa: E402
import ui.window  # noqa: E402
import ui.queue_panel  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from ui.widgets import decode_items  # noqa: E402

SECONDS = 3


def write_tone(path, seconds=SECONDS, rate=44100, freq=440):
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = b"".join(struct.pack("<hh", s, s) for s in (
        int(8000 * math.sin(2 * math.pi * freq * n / rate)) for n in range(rate * seconds)))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames)


@pytest.fixture(scope="session")
def audio_root(tmp_path_factory):
    root = tmp_path_factory.mktemp("lib") / "Musica"
    for artist, albums in {"Almendra": ["[1969] Almendra", "[1970] Almendra II"],
                           "Pescado Rabioso": ["[1973] Artaud"]}.items():
        for album in albums:
            for n in range(1, 5):
                write_tone(root / artist / album / f"0{n} - Tema {n}.wav", freq=220 * n)
    return root


@pytest.fixture(scope="session")
def qapp(tmp_path_factory):
    QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, str(tmp_path_factory.mktemp("settings")))
    ui.player_bar.Mpris = None
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, audio_root):
    from ui.window import Window
    QSettings("Vostighard", "Vostighard").clear()
    db = tmp_path / "v.db"
    con = connect(db)
    import_library(con, audio_root)
    con.close()
    w = Window(db_path=db, backup_dir=tmp_path / "backups", music_root=audio_root,
               cover_cache=tmp_path / "covers")
    w.engine.player["ao"] = "null"
    w.cid = col.create(w.con, "Rock")
    col.add(w.con, w.cid, "artist", artist_id(w, "Almendra"))
    w._refresh_panel(0)
    yield w
    w.close()


def wait(seconds):
    end = time.time() + seconds
    while time.time() < end:
        QCoreApplication.processEvents()
        time.sleep(0.01)


def wait_for(condition, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        QCoreApplication.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return False


def artist_id(w, name):
    return w.con.execute("SELECT id FROM artists WHERE name = ?", (name,)).fetchone()[0]


def album_id(w, title):
    return w.con.execute("SELECT id FROM albums WHERE title = ?", (title,)).fetchone()[0]


def test_backup_on_start(window, tmp_path):
    assert list((tmp_path / "backups").glob("vostighard-*.db"))


@pytest.mark.parametrize("mode", ["decay", "shuffle", "sequential"])
def test_playing_a_collection_fills_the_queue(window, mode):
    window.mode_combo.setCurrentIndex(window.mode_combo.findData(mode))
    window._play_collection(window.cid)
    window.dock.show()
    assert wait_for(lambda: window.queue_list.count() > 1)
    assert "current" in window.queue_states
    assert window.engine.current["artist"] == "Almendra"


def test_queued_track_plays_next(window):
    window._play_collection(window.cid)
    artaud = col.tracks_of_album(window.con, album_id(window, "Artaud"))[0]
    window._enqueue("track", artaud["id"], play_next=True)
    window.engine.next()
    assert window.engine.current["id"] == artaud["id"]


def test_natural_transition_is_preloaded(window):
    album = col.tracks_of_album(window.con, album_id(window, "Almendra"))
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("sequential"))
    window.engine.play(album[0], album)
    assert wait_for(lambda: len(window.engine.player.playlist) == 2)
    assert window.engine.player.playlist[1]["filename"] == album[1]["path"]
    assert wait_for(lambda: window.engine.current["id"] == album[1]["id"], timeout=SECONDS + 3)
    assert wait_for(lambda: window.engine.player.playlist[-1]["filename"] == album[2]["path"])


def test_playing_track_is_highlighted(window):
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("sequential"))
    window._go_to_album(album_id(window, "Almendra II"))
    window._table_double_clicked(2, 0)
    assert window.table.item(2, 1).font().bold()
    assert not window.table.item(0, 1).font().bold()
    window.engine.next()
    assert window.table.item(3, 1).font().bold() and not window.table.item(2, 1).font().bold()


def test_excluding_an_album_updates_tree_count_and_engine(window):
    from ui.window import EXCLUDED_ROLE
    window._play_collection(window.cid)
    window._show_collection(window.cid)
    assert window.collection_header.subtitle.text().startswith("8 temas")
    col.exclude(window.con, window.cid, "album", album_id(window, "Almendra II"))
    window._collection_changed(window.cid)
    assert window.collection_header.subtitle.text().startswith("4 temas")
    assert len(window.engine.tracks) == 4
    assert window.tree.topLevelItem(0).childCount() == 1           # excluded rows are hidden...
    window.btn_excluded.setChecked(True)                            # ...unless asked for
    album_item = window.tree.topLevelItem(0).child(1)
    assert album_item.data(0, EXCLUDED_ROLE) == "self"


def drop_on_panel(window, mime, row=None):
    panel = window.panel
    if row is None:
        pos = QPointF(20, panel.viewport().height() - 5)
    else:
        pos = QPointF(panel.visualItemRect(panel.item(row)).center())
    panel.dragMoveEvent(QDragMoveEvent(pos.toPoint(), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
    event = QDropEvent(pos, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    panel.dropEvent(event)
    QCoreApplication.processEvents()   # the drop is handled once the drag has ended
    return event.isAccepted()


def test_drag_artists_to_a_collection_and_to_empty_space(window, monkeypatch):
    window._show_library()
    for i in range(window.artist_grid.count()):
        window.artist_grid.item(i).setSelected(True)
    mime = window.artist_grid.mimeData(window.artist_grid.selectedItems())
    assert {kind for kind, _ in decode_items(mime)} == {"artist"}

    assert not drop_on_panel(window, mime, row=0)          # "Biblioteca" rejects drops
    assert not drop_on_panel(window, mime, row=1)          # "Más escuchados"
    assert not drop_on_panel(window, mime, row=2)          # "COLECCIONES" section label
    asked = []
    monkeypatch.setattr(window, "_confirm_repeated", lambda *a: asked.append(a) or "all")
    assert drop_on_panel(window, mime, row=3)              # "Rock", which already has Almendra
    assert len(asked) == 1
    assert len(col.items(window.con, window.cid)[0]) == 2

    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Nueva", True)))
    assert drop_on_panel(window, mime)
    assert len(col.items(window.con, col.create(window.con, "Nueva"))[0]) == 2


def test_grids_allow_dragging(window):
    for view in (window.artist_grid, window.album_grid, window.table, window.tree):
        assert view.dragEnabled()


def test_remove_from_collection_menu(window):
    almendra_ii = album_id(window, "Almendra II")
    menu = QMenu()
    sub = window._remove_from_collection_menu(menu, "album", almendra_ii)
    assert [a.text() for a in sub.actions()] == ["Rock"]
    window._take_out_of_collection("album", almendra_ii, window.cid)
    menu = QMenu()
    sub = window._remove_from_collection_menu(menu, "album", almendra_ii)
    assert not sub.isEnabled()
    assert len(col.tracks(window.con, window.cid)) == 4


def test_bit_perfect_fixes_volume_and_restores_it(window):
    window.btn_bit_perfect.setChecked(False)
    window.volume.setValue(60)
    window.btn_bit_perfect.setChecked(True)
    assert window.engine.player.volume == 100 and not window.volume.isEnabled()
    window.btn_bit_perfect.setChecked(False)
    assert window.engine.player.volume == 60 and window.volume.value() == 60


def test_album_page_header_and_columns(window):
    window._go_to_album(album_id(window, "Almendra II"))
    assert window.album_header.title.text() == "Almendra II"
    assert "4 temas" in window.album_header.subtitle.text()
    assert window.table.isColumnHidden(2) and window.table.isColumnHidden(3)
    window.album_header.link_activated.emit("artist")
    assert window.pages.currentIndex() == 1


def test_long_durations_show_hours():
    from ui.style import format_duration
    assert format_duration(59) == "0:59"
    assert format_duration(24471) == "6:47:51"


def test_session_is_restored_paused_where_it_was(window):
    tracks = col.tracks(window.con, window.cid)
    window.engine.play(tracks[5], tracks, window.cid)
    assert wait_for(lambda: window.engine.position_now() > 1)
    window._show_collection(window.cid)
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("sequential"))
    window._save_session()
    position = float(QSettings("Vostighard", "Vostighard").value("resume/position"))

    window.engine.player.stop()
    window._show_library()
    window._restore_session()
    assert window.current_collection == window.cid
    assert window.engine.current["id"] == tracks[5]["id"]
    assert window.engine.collection_id == window.cid
    assert wait_for(lambda: window.engine.player.time_pos is not None)
    assert abs(window.engine.position_now() - position) < 0.3
    assert window.engine.player.pause
    assert QSettings("Vostighard", "Vostighard").value("mode") == "sequential"


def test_search_box_shows_grouped_results_and_plays(window):
    from ui.window import PAGE_SEARCH
    window.search_box.setText("almendra ii")
    window._run_search()
    assert window.pages.currentIndex() == PAGE_SEARCH
    groups = [window.results.topLevelItem(i).text(0) for i in range(window.results.topLevelItemCount())]
    assert groups == ["ÁLBUMES  (1)", "TEMAS  (4)"]
    tracks = window.results.topLevelItem(1)
    window._result_activated(tracks.child(2), 0)
    assert window.engine.current["title"] == window.result_tracks[2]["title"]
    assert len(window.engine.tracks) == 4

    window._result_activated(window.results.topLevelItem(0).child(0), 0)
    assert window.album_header.title.text() == "Almendra II"

    window.search_box.setText("")
    window._run_search()      # nothing happens off the search page
    assert window.album_header.title.text() == "Almendra II"
    window.search_box.setText("zzz")
    window._run_search()
    assert window.results.topLevelItemCount() == 0
    assert window.search_header.subtitle.text() == "Sin resultados"


def test_sync_button_imports_new_album_in_background(window, audio_root):
    import shutil
    new_album = audio_root / "Vox Dei" / "[1971] La Biblia"
    write_tone(new_album / "01 - Genesis.wav", seconds=1)
    try:
        window._sync_library()
        assert not window.btn_sync.isEnabled()
        assert wait_for(lambda: window.sync is None, timeout=15)
        assert window.btn_sync.isEnabled()
        assert window.sync_status.text() == "Listo: 1 nuevo  ·  0 actualizados  ·  0 borrados"
        names = [window.artist_grid.item(i).text() for i in range(window.artist_grid.count())]
        assert "Vox Dei" in names
        assert list((window.backup_dir).glob("vostighard-*.db"))
    finally:
        shutil.rmtree(new_album.parent)


def test_listened_track_counts_in_table_and_most_played(window):
    from ui.window import MOST_PLAYED, PLAYS_COLUMN
    window._go_to_album(album_id(window, "Almendra II"))
    window._table_double_clicked(0, 0)
    first = window.table_rows[0]
    assert window.table.item(0, PLAYS_COLUMN).text() == ""
    assert wait_for(lambda: window.engine.current["id"] != first["id"], timeout=SECONDS + 3)
    assert window.table.item(0, PLAYS_COLUMN).text() == "1"

    window._refresh_panel(MOST_PLAYED)
    window._show_most_played()
    assert [t["id"] for t in window.table_rows] == [first["id"]]
    assert not window.album_header.cover.isVisible() and not window.table.isColumnHidden(2)


def test_cover_thumbnails_are_cached_on_disk(qapp, tmp_path):
    from PySide6.QtGui import QColor, QImage
    from ui.cover_loader import CoverLoader
    album, empty = tmp_path / "album", tmp_path / "sin tapa"
    album.mkdir()
    empty.mkdir()
    picture = QImage(600, 400, QImage.Format_RGB32)
    picture.fill(QColor("red"))
    picture.save(str(album / "cover.jpg"))
    calls = []

    def load(folder):
        loader = CoverLoader(tmp_path / "cache")
        got = {}
        for key, path in (("album:1", album), ("album:2", empty)):
            loader.request(key, lambda path=path: calls.append(path) or (path / "cover.jpg" if path == album else None),
                           lambda pm, key=key: got.__setitem__(key, pm), path)
        assert wait_for(lambda: len(got) == 2)
        loader.shutdown()
        return got

    first = load(album)
    assert first["album:1"] is not None and first["album:2"] is None and len(calls) == 2
    second = load(album)
    assert second["album:1"].width() == first["album:1"].width() and second["album:2"] is None
    assert len(calls) == 2                       # nothing resolved again
    (album / "back.jpg").write_bytes(b"")        # the folder changed: read it again
    load(album)
    assert len(calls) == 3


def test_equalizer_applies_live_and_pauses_with_bit_perfect(window):
    from player.equalizer import PRESETS
    window.btn_bit_perfect.setChecked(False)
    window._open_equalizer()
    dialog = window.eq_dialog
    dialog.preset.setCurrentText("Rock")
    dialog._preset_chosen(dialog.preset.currentIndex())
    assert dialog.enabled.isChecked()
    assert wait_for(lambda: window.engine.player.af, timeout=2)
    assert window.engine.player.af[0]["label"] == "eq"
    assert window.btn_eq.isChecked()
    assert QSettings("Vostighard", "Vostighard").value("eq_gains") == ",".join(str(g) for g in PRESETS["Rock"])

    window.btn_bit_perfect.setChecked(True)
    assert window.engine.player.af == [] and not window.btn_eq.isChecked()
    assert "Bit-perfect" in dialog.note.text()
    window.btn_bit_perfect.setChecked(False)
    assert window.engine.player.af and window.btn_eq.isChecked()

    dialog.enabled.setChecked(False)
    assert wait_for(lambda: window.engine.player.af == [], timeout=2)
    dialog.close()


def test_queue_rows_can_be_reordered_by_dropping(window):
    tracks = col.tracks(window.con, window.cid)
    window.mode_combo.setCurrentIndex(window.mode_combo.findData("shuffle"))
    window.engine.play(tracks[0], tracks, window.cid)
    window.engine.enqueue(tracks[1:4])
    window.dock.show()
    window._refresh_queue()
    q = window.queue_list
    rows = list(q.movable_rows)
    assert [window.queue_rows[r]["id"] for r in rows] == [t["id"] for t in tracks[1:4]]

    q.setCurrentRow(rows[-1])
    pos = q.visualItemRect(q.item(rows[0])).center()
    q.dropEvent(QDropEvent(QPointF(pos), Qt.MoveAction, q.model().mimeData([q.currentIndex()]),
                           Qt.LeftButton, Qt.NoModifier))
    assert [t["id"] for t in window.engine.order.queue] == [tracks[3]["id"], tracks[1]["id"], tracks[2]["id"]]
    assert wait_for(lambda: window.engine.player.playlist[-1]["filename"] == tracks[3]["path"])
    assert window.queue_rows[q.movable_rows.start]["id"] == tracks[3]["id"]

    q.setCurrentRow(window.queue_rows.index(window.engine.current))   # the current track cannot move
    q.dropEvent(QDropEvent(QPointF(pos), Qt.MoveAction, q.model().mimeData([q.currentIndex()]),
                           Qt.LeftButton, Qt.NoModifier))
    assert window.engine.order.queue[0]["id"] == tracks[3]["id"]


def test_volume_normalization_measures_in_background_and_applies(window):
    tracks = col.tracks(window.con, window.cid)
    window.btn_bit_perfect.setChecked(False)
    window.engine.play(tracks[0], tracks, window.cid)
    QSettings("Vostighard", "Vostighard").setValue("normalization", "track")
    window._apply_normalization()
    window._measure_loudness()
    assert wait_for(lambda: window.analyzer is None, timeout=30)
    assert window.sync_status.text().startswith("Volumen medido en")

    expected = window.engine.current_gain()
    assert expected is not None and -8 < expected < 0       # generated tones are louder than -18 LUFS
    assert wait_for(lambda: abs(window.engine.player.volume_gain - expected) < 0.01)

    window.btn_bit_perfect.setChecked(True)
    assert window.engine.player.volume_gain == 0 and window.engine.current_gain() is None
    window.btn_bit_perfect.setChecked(False)
    QSettings("Vostighard", "Vostighard").setValue("normalization", "off")
    window._apply_normalization()
    assert window.engine.player.volume_gain == 0


def answer(window, monkeypatch, reply):
    asked = []
    monkeypatch.setattr(window, "_confirm_repeated", lambda *a: asked.append(a) or reply)
    monkeypatch.setattr(ui.window, "ASK_DELAY_MS", 0)
    return asked


def test_adding_what_is_already_there_asks(window, monkeypatch):
    almendra_ii = album_id(window, "Almendra II")
    before = col.items(window.con, window.cid)
    asked = answer(window, monkeypatch, None)
    assert not window._add_refs(window.cid, [("album", almendra_ii)])   # in through the artist
    assert len(asked) == 1 and col.items(window.con, window.cid) == before

    answer(window, monkeypatch, "all")
    assert window._add_refs(window.cid, [("album", almendra_ii)])       # added on its own
    assert col.is_direct(window.con, window.cid, "album", almendra_ii)


def test_adding_an_artist_with_an_album_already_in(window, monkeypatch):
    other = col.create(window.con, "Otra")
    first = album_id(window, "Almendra")
    almendra = artist_id(window, "Almendra")
    col.add(window.con, other, "album", first)

    answer(window, monkeypatch, "skip")
    assert window._add_refs(other, [("artist", almendra)])
    artists, albums, _ = col.items(window.con, other)
    assert not artists and {a["title"] for a in albums} == {"Almendra", "Almendra II"}

    third = col.create(window.con, "Tercera")
    col.add(window.con, third, "album", first)
    answer(window, monkeypatch, "all")
    assert window._add_refs(third, [("artist", almendra)])
    artists, albums, _ = col.items(window.con, third)
    assert [a["id"] for a in artists] == [almendra] and not albums      # the album merged into the artist


def test_repeated_titles_ask_and_can_be_left_out(window, monkeypatch):
    other = col.create(window.con, "Otra")
    col.add(window.con, other, "album", album_id(window, "Artaud"))
    asked = answer(window, monkeypatch, None)
    assert window._add_refs(other, [("album", album_id(window, "Almendra II"))])   # same titles, other artist
    assert not asked

    first = album_id(window, "Almendra II")
    tracks = col.tracks_of_album(window.con, first)
    window.con.execute("UPDATE tracks SET title = '02 - Tema 1' WHERE id = ?", (tracks[1]["id"],))
    rock = window.cid
    col.remove(window.con, rock, "artist", artist_id(window, "Almendra"))
    col.add(window.con, rock, "track", tracks[0]["id"])
    assert not window._add_refs(rock, [("album", first)])           # cancelled
    same_name = asked[0][-1]
    assert [new["id"] for new, _ in same_name] == [tracks[1]["id"]]

    answer(window, monkeypatch, "skip")
    assert window._add_refs(rock, [("album", first)])
    ids = {t["id"] for t in col.tracks(window.con, rock)}
    assert tracks[0]["id"] in ids and tracks[1]["id"] not in ids and tracks[2]["id"] in ids


def test_drag_card_and_panel_glow_paint(window):
    from ui.widgets import NEW_COLLECTION, drag_card
    card = drag_card(None, "Un título muy largo " * 5, "3 temas", 3, 2.0)
    assert not card.isNull() and card.devicePixelRatio() == 2.0

    window.panel.resize(220, 500)
    window.panel.dragging = True
    window.panel._glow_on(NEW_COLLECTION)
    window.panel.grab()
    window.panel._glow_on(window.cid)
    window.panel.grab()
    window.panel._drag_ended()
    assert window.panel.glow_target is None and window.panel.glow == 0


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
def test_drag_ghost_follows_drags_inside_the_window(window):
    from PySide6.QtCore import QEvent, QPoint
    from ui.widgets import drag_card, encode_items
    from PySide6.QtGui import QDragEnterEvent
    window.show()
    ghost = window.drag_ghost
    ghost.start(drag_card(None, "Tema", "Tema", 1))
    mime = encode_items([("track", 1)])
    viewport = window.panel.viewport()
    QApplication.sendEvent(viewport, QDragEnterEvent(QPoint(10, 20), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
    assert ghost.label.isVisible()
    assert ghost.label.pos() == viewport.mapTo(window, QPoint(10, 20))
    ghost.stop()
    assert not ghost.label.isVisible()


def test_toast_shows_and_fades(window):
    window.show()
    window.toast.SHOW_MS = 50
    window.toast.show_text("3 temas agregados a «Rock»")
    assert window.toast.isVisible()
    assert wait_for(lambda: not window.toast.isVisible(), timeout=3)


def test_back_and_forward_through_pages(window):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QMouseEvent
    window._show_library()
    almendra = artist_id(window, "Almendra")
    window._go_to_artist(almendra)
    window._show_album(album_id(window, "Almendra II"))
    window._select_panel(window.cid)
    window._show_collection(window.cid)

    window.go_back()
    assert window.pages.currentIndex() == ui.window.PAGE_TRACKS and window.header_album_id == album_id(window, "Almendra II")
    window.go_back()
    assert window.pages.currentIndex() == ui.window.PAGE_ALBUMS and window.header_artist_id == almendra
    assert window._panel_id() == ui.window.LIBRARY

    # the mouse's back button, pressed over any widget of the window
    window.show()
    target = window.album_grid.viewport()
    press = QMouseEvent(QEvent.MouseButtonPress, QPointF(5, 5), QPointF(target.mapToGlobal(QPoint(5, 5))),
                        Qt.BackButton, Qt.BackButton, Qt.NoModifier)
    QApplication.sendEvent(target, press)
    assert window.pages.currentIndex() == ui.window.PAGE_ARTISTS

    window.go_forward()
    window.go_forward()
    window.go_forward()
    assert window.pages.currentIndex() == ui.window.PAGE_COLLECTION and window._panel_id() == window.cid

    window.go_back()
    window._show_most_played()                     # a new page clears what was ahead
    window.go_forward()
    assert window.history.current == ("most_played",)


def test_history_skips_what_was_deleted(window):
    other = col.create(window.con, "Borrar")
    window._refresh_panel(ui.window.LIBRARY)
    window._show_library()
    window._show_collection(other)
    window._show_collection(window.cid)
    col.delete(window.con, other)
    window.go_back()
    assert window.history.current == ("library",)


def test_search_steps_are_one_history_entry(window):
    window._show_library()
    for text in ("al", "alm", "almendra"):
        window.search_box.setText(text)
        window._run_search()
    window._go_to_artist(artist_id(window, "Almendra"))
    window.go_back()
    assert window.history.current == ("search", "almendra") and window.search_box.text() == "almendra"
    window.go_back()
    assert window.history.current == ("library",) and window.search_box.text() == ""


def test_queue_button_pulses_when_adding(window, monkeypatch):
    pulses = []
    monkeypatch.setattr(ui.queue_panel, "float_badge", lambda anchor, text: pulses.append(text))
    tracks = col.tracks(window.con, window.cid)
    window.engine.enqueue(tracks[:1])                 # nothing playing: it starts, no pulse
    window.engine.enqueue(tracks[1:4])
    window.engine.play_next(tracks[4:5])
    assert pulses == ["+3", "+1"]


def test_excluding_fades_the_rows(window, monkeypatch):
    from ui.style import EXCLUDED
    monkeypatch.setattr(ui.window, "TREE_FADE_MS", 80)
    window._show_collection(window.cid)
    almendra_ii = album_id(window, "Almendra II")
    window._change_with_fade(window.cid, lambda: window._take_out_rows(
        window.cid, [("exclude", "album", almendra_ii)]))
    album = window.tree.topLevelItem(0).child(1)
    assert window.tree_fade is not None
    assert album.foreground(0).color() != QColor(EXCLUDED)        # still fading
    assert wait_for(lambda: album.foreground(0).color() == QColor(EXCLUDED))
    window._change_with_fade(window.cid, lambda: col.include(window.con, window.cid, "album", almendra_ii))
    window._show_collection(window.cid, keep_state=True)          # a rebuild mid-fade is safe
    wait(0.15)


def tree_keys(window):
    return {path[-1]: it for path, it in window._tree_items_by_path().items()}


def test_take_out_many_rows_then_they_disappear(window, monkeypatch):
    from ui.window import EXCLUDED_ROLE
    monkeypatch.setattr(ui.window, "TREE_FADE_MS", 30)
    monkeypatch.setattr(ui.window, "LEAVE_SECONDS", 0.2)
    col.add(window.con, window.cid, "album", album_id(window, "Artaud"))
    window._show_collection(window.cid)
    window.tree.expandAll()
    keys = tree_keys(window)
    almendra_ii = album_id(window, "Almendra II")
    first_track = col.tracks_of_album(window.con, album_id(window, "Almendra"))[0]["id"]
    window.tree.clearSelection()
    for key in (("album", almendra_ii), ("track", first_track), ("album", album_id(window, "Artaud"))):
        keys[key].setSelected(True)
    menu_rows = []

    def read_and_close():
        popup = QApplication.activePopupWidget()
        menu_rows.append([x.text() for x in popup.actions()])
        popup.close()

    QTimer.singleShot(100, read_and_close)
    window._tree_menu(window.tree.visualItemRect(keys[("album", almendra_ii)]).center())
    assert "Quitar de la colección (3)" in menu_rows[0]

    window._change_with_fade(window.cid, lambda: window._take_out_rows(window.cid, [
        ("exclude", "album", almendra_ii), ("exclude", "track", first_track),
        ("remove", "album", album_id(window, "Artaud"))]))
    assert len(col.tracks(window.con, window.cid)) == 3                # already out of what plays
    keys = tree_keys(window)
    assert keys[("album", album_id(window, "Artaud"))].data(0, EXCLUDED_ROLE) == "removed"   # still shown, grey
    assert keys[("album", almendra_ii)].data(0, EXCLUDED_ROLE) == "self"

    assert wait_for(lambda: not window.leaving and window.tree_fade is None or
                    ("album", almendra_ii) not in tree_keys(window), timeout=3)
    assert wait_for(lambda: ("album", album_id(window, "Artaud")) not in tree_keys(window), timeout=3)
    keys = tree_keys(window)
    assert ("album", almendra_ii) not in keys and ("track", first_track) not in keys


def test_bring_back_a_removed_row(window, monkeypatch):
    monkeypatch.setattr(ui.window, "TREE_FADE_MS", 30)
    artaud = album_id(window, "Artaud")
    col.add(window.con, window.cid, "album", artaud)
    window._show_collection(window.cid)
    window._change_with_fade(window.cid, lambda: window._take_out_rows(window.cid, [("remove", "album", artaud)]))
    window._change_with_fade(window.cid, lambda: window._bring_back_rows(window.cid, [("add", "album", artaud)]))
    assert col.is_direct(window.con, window.cid, "album", artaud) and not window.leaving


def grid_names(grid):
    return [(grid.item(i).text(), bool(grid.item(i).data(ui.window.FOLDER_ROLE))) for i in range(grid.count())]


def drop_on_grid_item(grid, sources, target):
    """Drop the grid items named in sources on the item named target (same grid)."""
    grid.clearSelection()
    items = {grid.item(i).text(): grid.item(i) for i in range(grid.count())}
    for name in sources:
        items[name].setSelected(True)
    mime = grid.mimeData(grid.selectedItems())
    pos = QPointF(grid.visualItemRect(items[target]).center())

    class Drop(QDropEvent):
        def source(self):
            return grid

    class Move(QDragMoveEvent):
        def source(self):
            return grid

    grid.dragMoveEvent(Move(pos.toPoint(), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
    lit = grid.glow_item is items[target]
    event = Drop(pos, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    grid.dropEvent(event)
    QCoreApplication.processEvents()
    return lit


def letter_grid(names, folders=()):
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QListWidgetItem
    from ui.widgets import FOLDER_ROLE, DragGrid, LetterBar
    grid = DragGrid("artist", QSize(60, 60), QSize(90, 90))
    for name in folders:
        folder = QListWidgetItem(name)
        folder.setData(FOLDER_ROLE, True)
        grid.addItem(folder)
    for name in names:
        grid.addItem(QListWidgetItem(name))
    letters = LetterBar(grid)
    from PySide6.QtWidgets import QHBoxLayout, QWidget
    holder = QWidget()   # as in the window: Qt owns and deletes both together
    lay = QHBoxLayout(holder)
    lay.addWidget(grid)
    lay.addWidget(letters)
    holder.resize(430, 560)
    holder.show()
    wait(0.05)
    grid.holder = holder
    return grid, letters


def test_the_letter_bar_jumps_to_artists_not_to_folders(qapp):
    names = [f"{letter} artista {i}" for letter in "ABMPZ" for i in range(12)]
    grid, letters = letter_grid(names, folders=["Metal", "Punk"])
    at_top = lambda name: abs(grid.visualItemRect(grid.findItems(name, Qt.MatchExactly)[0]).top()) <= 2
    letters.jump("M")
    assert at_top("M artista 0") and not at_top("Metal")   # the artist, not the Metal folder
    assert letters._current() == "M"
    letters.jump("C")                 # nothing under C: the next letter that has something
    assert at_top("M artista 0")
    letters.jump("▲")
    assert at_top("Metal") and letters._current() == "▲"
    letters.jump("Z")
    assert grid.verticalScrollBar().value() > 0
    grid.clear()
    grid.addItem("Nuevo")
    assert "N" in letters._targets() and "A" not in letters._targets()   # follows the grid's changes


def test_hovering_a_letter_while_dragging_from_the_grid_jumps_there(qapp):
    from PySide6.QtCore import QMimeData
    grid, letters = letter_grid([f"{letter} artista {i}" for letter in "ABMPZ" for i in range(12)])

    class Move(QDragMoveEvent):
        def __init__(self, y, source):
            super().__init__(QPointF(10, y).toPoint(), Qt.CopyAction, QMimeData(), Qt.LeftButton, Qt.NoModifier)
            self.from_ = source

        def source(self):
            return self.from_

    y_of = lambda letter: (letters.LETTERS.index(letter) + 0.5) * letters.height() / len(letters.LETTERS)
    letters.dragMoveEvent(Move(y_of("P"), grid))
    assert abs(grid.visualItemRect(grid.findItems("P artista 0", Qt.MatchExactly)[0]).top()) <= 2
    assert letters.hovered == "P"
    letters.dragLeaveEvent(None)
    assert letters.hovered is None


def test_library_order_and_grid_size_are_chosen_and_remembered(window, monkeypatch):
    from core import library_order, stats
    from ui.style import GRID_COVER, GRID_COVER_STEP
    window._show_library()
    assert grid_names(window.artist_grid) == [("Almendra", False), ("Pescado Rabioso", False)]
    assert window.artist_letters.isVisibleTo(window)

    track = window.con.execute(
        "SELECT t.id FROM tracks t JOIN albums al ON al.id = t.album_id WHERE al.artist_id = ?",
        (artist_id(window, "Pescado Rabioso"),)).fetchone()[0]
    stats.record(window.con, track)
    box = window.library_order_box
    box.activated.emit([box.itemData(i) for i in range(box.count())].index(library_order.MOST_PLAYED))
    assert grid_names(window.artist_grid) == [("Pescado Rabioso", False), ("Almendra", False)]
    assert not window.artist_letters.isVisibleTo(window)   # letters only make sense by name
    assert window.folder_order_box.currentData() == library_order.MOST_PLAYED
    assert QSettings("Vostighard", "Vostighard").value("library_order") == library_order.MOST_PLAYED

    from PySide6.QtGui import QWheelEvent
    def ctrl_wheel(notches):
        e = QWheelEvent(QPointF(10, 10), QPointF(10, 10), QPoint(), QPoint(0, 120 * notches),
                        Qt.NoButton, Qt.ControlModifier, Qt.NoScrollPhase, False)
        window.artist_grid.wheelEvent(e)
    ctrl_wheel(-2)
    assert window.grid_cover == GRID_COVER - 2 * GRID_COVER_STEP
    assert window.album_grid.iconSize().width() == window.grid_cover == window.folder_grid.iconSize().width()
    assert int(QSettings("Vostighard", "Vostighard").value("grid_cover")) == window.grid_cover
    for _ in range(20):
        ctrl_wheel(1)
    from ui.style import COVER_SIZE
    assert window.grid_cover == COVER_SIZE   # no bigger than the images


def test_dragging_near_an_edge_scrolls_the_grid_to_reach_a_far_target(qapp):
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QListWidgetItem
    from ui.widgets import DragGrid
    grid = DragGrid("artist", QSize(60, 60), QSize(90, 90))
    for i in range(300):
        grid.addItem(QListWidgetItem(f"Artista {i:03}"))
    grid.accept_drops_on_items(lambda target, sources: True)
    grid.resize(400, 300)
    grid.show()
    wait(0.05)
    bar = grid.verticalScrollBar()
    bar.setValue(bar.maximum())
    last = grid.item(299)
    last.setSelected(True)
    mime = grid.mimeData([last])

    class Move(QDragMoveEvent):
        def source(self):
            return grid

    def move_to(y):
        grid.dragMoveEvent(Move(QPointF(150, y).toPoint(), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))

    move_to(150)   # the middle: nothing scrolls
    wait(0.1)
    assert bar.value() == bar.maximum()
    move_to(2)     # right at the top edge, and the mouse stays still
    assert wait_for(lambda: bar.value() == 0, timeout=10)
    assert wait_for(lambda: not grid.edge_timer.isActive())   # stops by itself at the end
    assert grid.glow_item is grid.itemAt(QPointF(150, 2).toPoint())   # what is under the mouse now lights up

    bar.setValue(bar.maximum() // 2)
    move_to(2)
    wait(0.1)
    grid.dragLeaveEvent(None)
    stopped = bar.value()
    wait(0.1)
    assert bar.value() == stopped and grid.glow_item is None


def test_drop_artist_on_artist_makes_a_folder(window, monkeypatch):
    monkeypatch.setattr(ui.window, "ASK_DELAY_MS", 1)
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Rock nacional", True)))
    window._show_library()
    assert drop_on_grid_item(window.artist_grid, ["Pescado Rabioso"], "Almendra")
    assert grid_names(window.artist_grid) == [("Rock nacional", True)]
    assert col.artists(window.con).__len__() == 2   # nothing merged

    folder = window.artist_grid.item(0)
    refs = decode_items(window.artist_grid.mimeData([folder]))
    assert refs == [("artist", artist_id(window, "Almendra")), ("artist", artist_id(window, "Pescado Rabioso"))]

    window._artist_grid_activated(folder)
    assert window.pages.currentIndex() == ui.window.PAGE_FOLDER
    assert grid_names(window.folder_grid) == [("Almendra", False), ("Pescado Rabioso", False)]
    window._go_to_artist(artist_id(window, "Almendra"))
    assert window.artist_header.back.text() == "← Rock nacional"
    window._artist_back()
    assert window.pages.currentIndex() == ui.window.PAGE_FOLDER
    window.go_back()
    assert window.pages.currentIndex() == ui.window.PAGE_ALBUMS

    assert len(window._tracks_of("folder", folder.data(Qt.UserRole))) == 12


def test_dropping_on_itself_or_cancelling_does_nothing(window, monkeypatch):
    monkeypatch.setattr(ui.window, "ASK_DELAY_MS", 1)
    window._show_library()
    assert not drop_on_grid_item(window.artist_grid, ["Almendra"], "Almendra")
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("", False)))
    drop_on_grid_item(window.artist_grid, ["Pescado Rabioso"], "Almendra")
    assert grid_names(window.artist_grid) == [("Almendra", False), ("Pescado Rabioso", False)]


def test_folder_menu_actions(window, monkeypatch):
    from core import folders as fo
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Setentas", True)))
    window._show_library()
    window._move_to_folder([artist_id(window, "Almendra")], None)
    assert grid_names(window.artist_grid) == [("Setentas", True), ("Pescado Rabioso", False)]
    folder_id = fo.list_all(window.con)[0]["id"]
    window._move_to_folder([artist_id(window, "Pescado Rabioso")], folder_id)
    assert grid_names(window.artist_grid) == [("Setentas", True)]

    window._show_folder(folder_id)
    window._take_out_of_folder([artist_id(window, "Pescado Rabioso")])
    assert grid_names(window.folder_grid) == [("Almendra", False)]
    window._take_out_of_folder([artist_id(window, "Almendra")])   # empty: back to the library
    assert window.pages.currentIndex() == ui.window.PAGE_ARTISTS
    assert grid_names(window.artist_grid) == [("Almendra", False), ("Pescado Rabioso", False)]


def test_artist_menu_offers_folders_for_the_whole_selection(window):
    from core import folders as fo
    fo.create(window.con, "Setentas", [artist_id(window, "Almendra")])
    menu = QMenu()
    both = [artist_id(window, "Almendra"), artist_id(window, "Pescado Rabioso")]
    actions = window._folder_actions(menu, both)
    texts = [a.text() for a in actions]
    assert "Setentas" in texts and "Nueva carpeta..." in texts
    assert "Sacar de «Setentas»" in texts


def test_loudness_is_measured_for_a_paired_phone_even_with_normalization_off(window):
    from server import devices
    QSettings("Vostighard", "Vostighard").setValue("normalization", "off")
    window._measure_loudness()
    assert window.analyzer is None
    devices.pair(window.con, "Celular")
    window._measure_loudness()
    assert window.analyzer is not None
    assert wait_for(lambda: window.analyzer is None, timeout=30)
    assert window.con.execute("SELECT COUNT(*) FROM loudness").fetchone()[0] > 0


def test_phones_dialog_pairs_with_a_qr_and_revokes(window, monkeypatch):
    from PySide6.QtWidgets import QDialog, QLabel
    from server import devices, publish
    from ui import phones_dialog
    from ui.phones_dialog import PairDialog, PhonesDialog
    monkeypatch.setattr(devices, "tailscale_url", lambda: "https://pc.example.ts.net")
    monkeypatch.setattr(publish, "status", lambda: publish.EASY)

    def answer(self):
        self.name.setText("Celular de prueba")
        assert self.guest.isChecked()   # a new phone is a guest unless told otherwise
        return QDialog.Accepted
    monkeypatch.setattr(PairDialog, "exec", answer)
    shown = []
    monkeypatch.setattr(phones_dialog.QrDialog, "exec", lambda self: shown.append(self.findChildren(QLabel)))
    dialog = PhonesDialog(window, window.con)
    assert dialog.easy.isChecked() and not dialog.private.isChecked()
    assert not dialog.revoke.isEnabled() and not dialog.guest.isEnabled()
    dialog._pair()
    assert [(d["name"], d["guest"]) for d in devices.list_all(window.con)] == [("Celular de prueba", 1)]
    assert shown and any(label.pixmap() is not None and not label.pixmap().isNull() for label in shown[0])

    dialog.list.setCurrentRow(0)
    assert "invitado" in dialog.list.item(0).text() and dialog.guest.text() == "Hacer propio"
    dialog._toggle_guest()
    assert devices.list_all(window.con)[0]["guest"] == 0 and dialog.guest.text() == "Hacer invitado"
    assert "invitado" not in dialog.list.item(0).text()

    assert dialog.revoke.isEnabled()
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    dialog._revoke()
    assert devices.list_all(window.con) == []


def test_phones_dialog_changes_the_connection_and_shows_tailscale_s_link(window, monkeypatch):
    from server import publish
    from ui.phones_dialog import PhonesDialog
    monkeypatch.setattr(publish, "status", lambda: publish.PRIVATE)
    script = "echo 'Funnel is not enabled. To enable, visit:'; echo '  https://login.tailscale.com/f/funnel?node=x'; sleep 0.3"
    monkeypatch.setattr(publish, "commands", lambda mode, current: [["sh", "-c", script], ["true"]])
    dialog = PhonesDialog(window, window.con)
    assert dialog.private.isChecked()
    dialog.easy.click()
    assert wait_for(lambda: "login.tailscale.com/f/funnel" in dialog.connection.text())
    assert not dialog.easy.isEnabled()   # one change at a time
    monkeypatch.setattr(publish, "status", lambda: publish.EASY)
    assert wait_for(lambda: dialog.process is None)
    assert dialog.easy.isChecked() and dialog.easy.isEnabled() and "código" in dialog.connection.text()


def test_pairing_code_is_what_the_app_reads():
    import json
    from server import devices
    assert json.loads(devices.pairing_code("https://pc.x.ts.net", "abc")) == {"url": "https://pc.x.ts.net", "token": "abc"}


@pytest.mark.skipif(sys.platform == "win32", reason="os.kill ends the process on Windows")
def test_a_termination_signal_closes_like_the_window_does(window, qapp):
    import signal
    from ui.window import close_on_signals
    tracks = col.tracks(window.con, window.cid)
    window.engine.play(tracks[1], tracks, window.cid)
    window.show()
    old = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
    try:
        close_on_signals(qapp, window)
        os.kill(os.getpid(), signal.SIGTERM)
        assert wait_for(lambda: not window.isVisible())
    finally:
        signal.set_wakeup_fd(-1)
        for s, handler in old.items():
            signal.signal(s, handler)
    assert int(QSettings("Vostighard", "Vostighard").value("resume/track_id")) == tracks[1]["id"]
    assert (window.backup_dir / "colecciones.json").exists()


def playing_almendra(window):
    tracks = col.tracks_of_album(window.con, album_id(window, "Almendra"))
    window.engine.play(tracks[0], tracks)
    assert wait_for(lambda: window.engine.player.time_pos is not None)
    return tracks


def test_pausing_fades_out_and_resuming_fades_in(window):
    e = window.engine
    window.volume.setValue(80)
    playing_almendra(window)
    e.toggle_pause()
    assert e.is_paused() and not e.player.pause      # still sounding, going down
    assert wait_for(lambda: e.player.pause)
    assert e.player.volume == 80                     # back to the asked volume while paused

    e.toggle_pause()
    assert not e.player.pause and e.player.volume < 80
    window.volume.setValue(60)                       # moved during the fade: it ends there
    assert wait_for(lambda: not e._fade_timer.isActive())
    assert e.player.volume == 60


def test_resuming_halfway_through_a_fade_out_goes_back_up(window):
    e = window.engine
    playing_almendra(window)
    e.pause()
    e.resume()
    assert not e.is_paused()
    assert wait_for(lambda: not e._fade_timer.isActive())
    assert not e.player.pause and e.player.volume == window.volume.value()


def test_changing_track_during_a_fade_leaves_the_volume_whole(window):
    e = window.engine
    window.btn_bit_perfect.setChecked(True)
    playing_almendra(window)
    e.pause()
    e.next()
    assert not e.is_paused() and e.player.volume == 100


def test_without_fades_pause_is_immediate(window):
    e = window.engine
    e.fade = False
    playing_almendra(window)
    e.pause()
    assert e.player.pause
    e.resume()
    assert not e.player.pause and e.player.volume == window.volume.value()


def wheel(view, notches, pixels=False):
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    point = QPointF(10, 10)
    event = QWheelEvent(point, view.viewport().mapToGlobal(point), QPoint(0, -40 if pixels else 0),
                        QPoint(0, int(-120 * notches)), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(view.viewport(), event)


def test_the_mouse_wheel_glides_a_fixed_distance(window):
    from PySide6.QtWidgets import QListWidget
    from ui.widgets import WHEEL_STEP_PX
    view = QListWidget(window)
    view.addItems([f"Tema {i}" for i in range(300)])
    view.resize(300, 200)
    view.show()
    QApplication.sendEvent(view, QEvent(QEvent.Polish))
    bar = view.verticalScrollBar()
    assert view.verticalScrollMode() == QListWidget.ScrollPerPixel
    wheel(view, 1)
    wheel(view, 1)                       # a second notch while gliding adds up
    assert bar.value() < 2 * WHEEL_STEP_PX
    assert wait_for(lambda: bar.value() == 2 * WHEEL_STEP_PX)
    wheel(view, -5)                      # never past the top
    assert wait_for(lambda: bar.value() == 0)


def test_missing_files_offer_to_update_the_library(window, monkeypatch):
    album = album_id(window, "Almendra II")
    window.con.execute("UPDATE tracks SET path = '/no/existe/' || id || '.wav' WHERE album_id = ?", (album,))
    window.con.commit()
    asked, synced = [], []
    monkeypatch.setattr(window, "_ask_sync", lambda missing: asked.append(missing) or True)
    monkeypatch.setattr(window, "_sync_library", lambda: synced.append(True))
    tracks = col.tracks_of_album(window.con, album)
    window.engine.play(tracks[0], tracks, None)
    assert wait_for(lambda: asked, timeout=10)
    assert 1 <= asked[0] <= len(tracks)
    assert synced and "No encuentro" in window.np_sub.text()


def test_a_jam_lives_in_the_desktop_and_keeps_its_key(window):
    handle = window.remote.handle
    assert handle("state", {})["jam"] is None
    key = handle("jam", {"on": True})["jam"]
    assert len(key) >= 20 and handle("jam", {"on": True})["jam"] == key
    window._play_collection(window.cid)
    assert wait_for(lambda: handle("state", {})["heard"])
    state = handle("state", {})
    assert state["next_id"] == window.engine.order.peek()["id"]
    before = state["at"] - state["heard"]
    wait(0.5)
    state = handle("state", {})
    assert abs(state["at"] - state["heard"] - before) < 0.3   # position and clock move together
    assert handle("jam", {"on": False})["jam"] is None
    assert handle("jam", {"on": True})["jam"] != key


def test_jam_guests_share_the_desktops_queue(window):
    handle = window.remote.handle
    key = handle("jam", {"on": True})["jam"]
    window._play_collection(window.cid)
    order = window.engine.order
    ana = handle("jam_join", {"key": key, "name": "Ana"})["token"]
    beto = handle("jam_join", {"key": key, "name": "Beto"})["token"]
    track_id = order.tracks[0]["id"]
    handle("jam_add", {"key": key, "token": ana, "track_id": track_id})
    with pytest.raises(ValueError, match="ya está"):
        handle("jam_add", {"key": key, "token": beto, "track_id": track_id})
    window.engine.play_next([order.tracks[0]])   # the host queues the same one, ahead
    state = handle("jam_state", {"present": [ana]})
    assert [q["by"] for q in state["queue"]] == [None, "Ana"]
    assert [p["name"] for p in state["people"]] == ["Ana", "Beto"]
    entry = state["queue"][1]["entry"]
    with pytest.raises(ValueError, match="vos"):
        handle("jam_take_out", {"key": key, "token": beto, "entry": entry})
    handle("jam_take_out", {"key": key, "token": ana, "entry": entry})
    assert [q["by"] for q in handle("jam_state", {})["queue"]] == [None]
    with pytest.raises(ValueError):
        handle("jam_take_out", {"key": key, "token": ana, "entry": entry})
    handle("dequeue", {"track_id": track_id})
    handle("jam_add", {"key": key, "token": ana, "track_id": track_id})
    window.engine.next()
    assert handle("jam_state", {})["by"] == "Ana"   # still known while it plays
    for wrong in ({"key": "otra", "token": ana}, {"key": key, "token": "otra"}):
        with pytest.raises(ValueError):
            handle("jam_add", {**wrong, "track_id": track_id})
    handle("jam", {"on": False})
    assert "people" not in handle("jam_state", {})


def test_the_host_runs_the_jam_from_its_window(window, monkeypatch):
    from ui import jam_dialog
    monkeypatch.setattr(jam_dialog.devices, "tailscale_url", lambda: "https://pc.red.ts.net")
    monkeypatch.setattr(jam_dialog.publish, "status", lambda: "easy")
    monkeypatch.setattr(jam_dialog, "server_running", lambda: False)
    handle = window.remote.handle
    window.btn_jam.click()
    dialog = window.jam_dialog
    assert not window.btn_jam.isChecked() and dialog.intro.isVisible()
    dialog.start.click()
    assert window.remote.jam is None and "servidor" in dialog.problem.text()
    monkeypatch.setattr(jam_dialog, "server_running", lambda: True)
    dialog.start.click()
    key = window.remote.jam.key
    assert window.btn_jam.isChecked() and dialog.running.isVisible()
    assert dialog.link.text() == f"https://pc.red.ts.net/jam/{key}"

    window._play_collection(window.cid)
    engine = window.engine
    ana = handle("jam_join", {"key": key, "name": "Ana"})["token"]
    assert dialog.people.count() == 1
    with pytest.raises(ValueError, match="maneja"):
        handle("jam_control", {"key": key, "token": ana, "action": "pause"})
    dialog.control.setChecked(True)
    handle("jam_control", {"key": key, "token": ana, "action": "pause"})
    assert engine.is_paused()
    handle("jam_control", {"key": key, "token": ana, "action": "resume"})

    mine, hers = engine.order.tracks[0], engine.order.tracks[1]
    handle("jam_add", {"key": key, "token": ana, "track_id": hers["id"]})
    engine.enqueue([mine])
    window._play_collection(window.cid)   # the host's own queue goes, the guests' stays
    assert [t["id"] for t in engine.order.queue] == [hers["id"]]
    assert engine.order.peek()["id"] == hers["id"]
    dialog.people.setCurrentRow(0)
    dialog.put_out.click()
    assert engine.order.queue == [] and dialog.people.count() == 0
    dialog.open.setChecked(False)
    with pytest.raises(ValueError, match="gente nueva"):
        handle("jam_join", {"key": key, "name": "Beto"})
    dialog.end.click()
    assert window.remote.jam is None and not window.btn_jam.isChecked() and dialog.intro.isVisible()
    engine.enqueue([mine])
    window._play_collection(window.cid)
    assert engine.order.queue == []   # without a jam, as always
