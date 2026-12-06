import sqlite3
from pathlib import Path

from fastapi import APIRouter, Body, Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response

from core import __version__
from core import collection as col
from core import folders as fo
from core import loudness
from core.database import connect
from core.search import search
from server import API_VERSION, devices
from server.covers import CACHE_DIR, thumbnail
from server.sessions import SessionError, Sessions

MEDIA_TYPES = {
    ".flac": "audio/flac", ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".opus": "audio/ogg",
    ".m4a": "audio/mp4", ".wav": "audio/wav", ".ape": "audio/x-ape", ".wv": "audio/x-wavpack",
}


def _track(t):
    return {"id": t["id"], "title": t["title"], "duration": t["duration"],
            "album_id": t["album_id"], "album": t["album"], "year": t["year"],
            "artist_id": t["artist_id"], "artist": t["artist"],
            "format": Path(t["path"]).suffix.lstrip(".").lower()}


def _playable(con, t):
    """A track about to play, with its volume normalization gains in dB (None: not measured yet)."""
    return {**_track(t), "track_gain": loudness.track_gain(con, t["id"]),
            "album_gain": loudness.album_gain(con, t["album_id"])}


def _album(a, artist=None):
    out = {"id": a["id"], "title": a["title"], "year": a["year"]}
    if artist is not None:
        out.update(artist_id=artist["id"], artist=artist["name"])
    return out


def open_db(db_path):
    """One connection per request. FastAPI may close it from another worker thread than the
    one that opened it, so SQLite's same-thread check is off (it is never used concurrently)."""
    con = sqlite3.connect(db_path, timeout=10, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def create_app(db_path, cover_cache=CACHE_DIR):
    connect(db_path).close()   # creates or migrates the schema once

    def db():
        con = open_db(db_path)
        try:
            yield con
        finally:
            con.close()

    def device(request: Request, con=Depends(db)):
        auth = request.headers.get("authorization", "")
        found = devices.check(con, auth[7:] if auth.lower().startswith("bearer ") else "")
        if found is None:
            raise HTTPException(401, "Dispositivo no vinculado")
        return found

    app = FastAPI(title="Vostighard", docs_url=None, redoc_url=None, openapi_url=None)
    sessions = Sessions()

    def playing(con, call):
        """Run a session call; 404 if the device has no session (e.g. the server restarted)."""
        try:
            state = call()
            if state is not None:
                state = {**state, "current": state["current"] and _playable(con, state["current"]),
                         "next": state["next"] and _playable(con, state["next"])}
            return state
        except KeyError:
            raise HTTPException(404, "No hay nada sonando")
        except SessionError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/v1/info")
    def info():
        return {"app": "vostighard", "version": __version__, "api": API_VERSION}

    api = APIRouter(prefix="/api/v1", dependencies=[Depends(device)])

    @api.get("/me")
    def me(dev=Depends(device), con=Depends(db)):
        devices.seen(con, dev["id"])
        return {"device": dev["name"]}

    @api.get("/library")
    def library(con=Depends(db)):
        """Folders and artists, as the library grid shows them."""
        members = {row[0]: row[1] for row in con.execute("SELECT artist_id, folder_id FROM artist_folder_members")}
        counts = {row[0]: row[1] for row in con.execute("SELECT artist_id, COUNT(*) FROM albums GROUP BY artist_id")}
        return {
            "folders": [{"id": f["id"], "name": f["name"]} for f in fo.list_all(con)],
            "artists": [{"id": a["id"], "name": a["name"], "folder_id": members.get(a["id"]),
                         "albums": counts.get(a["id"], 0)} for a in col.artists(con)],
        }

    @api.get("/artists/{artist_id}")
    def artist(artist_id: int, con=Depends(db)):
        a = col.artist(con, artist_id)
        if a is None:
            raise HTTPException(404, "No existe ese artista")
        folder = fo.folder_of(con, artist_id)
        return {"id": a["id"], "name": a["name"], "folder_id": folder["id"] if folder else None,
                "albums": [_album(al) for al in col.albums_of_artist(con, artist_id)]}

    @api.get("/albums/{album_id}")
    def album(album_id: int, con=Depends(db)):
        al = col.album(con, album_id)
        if al is None:
            raise HTTPException(404, "No existe ese álbum")
        return {**_album(al, col.artist(con, al["artist_id"])),
                "tracks": [_track(t) for t in col.tracks_of_album(con, album_id)]}

    @api.get("/collections")
    def collections(con=Depends(db)):
        return [{"id": c["id"], "name": c["name"], "tracks": len(col.tracks(con, c["id"]))}
                for c in col.list_all(con)]

    @api.get("/collections/{collection_id}")
    def collection(collection_id: int, con=Depends(db)):
        row = con.execute("SELECT name FROM collections WHERE id = ?", (collection_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "No existe esa colección")
        name = row["name"]
        artists, albums, tracks = col.items(con, collection_id)
        return {
            "id": collection_id, "name": name,
            "artists": [{"id": a["id"], "name": a["name"]} for a in artists],
            "albums": [{"id": a["id"], "title": a["title"], "year": a["year"],
                        "artist_id": a["artist_id"], "artist": a["artist"]} for a in albums],
            "tracks": [_track(t) for t in tracks],
            "excluded": [{"kind": kind, "id": item_id} for kind, item_id in sorted(col.exclusions(con, collection_id))],
        }

    @api.get("/search")
    def find(q: str = Query(max_length=200), con=Depends(db)):
        artists, albums, tracks = search(con, q)
        return {"artists": [{"id": a["id"], "name": a["name"]} for a in artists],
                "albums": [{"id": a["id"], "title": a["title"], "year": a["year"],
                            "artist_id": a["artist_id"], "artist": a["artist"]} for a in albums],
                "tracks": [_track(t) for t in tracks]}

    @api.get("/covers/{kind}/{item_id}")
    def cover(kind: str, item_id: int, size: int = Query(320, ge=32, le=2048), con=Depends(db)):
        row = {"artist": col.artist, "album": col.album}.get(kind, lambda *_: None)(con, item_id)
        data = thumbnail(kind, row, size, cover_cache) if row is not None else None
        if data is None:
            raise HTTPException(404, "Sin imagen")
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @api.get("/tracks/{track_id}/stream")
    def stream(track_id: int, con=Depends(db)):
        """The original file, untouched; Range requests let the app seek."""
        t = col.track(con, track_id)
        if t is None or not Path(t["path"]).is_file():
            raise HTTPException(404, "No se encuentra el archivo")
        path = Path(t["path"])
        return FileResponse(path, media_type=MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"))

    @api.post("/session")
    def start(kind: str = Body(), id: int = Body(), mode: str = Body("decay"), track_id: int | None = Body(None),
              dev=Depends(device), con=Depends(db)):
        """Play a collection, album, artist or folder; the server keeps the order."""
        return playing(con, lambda: sessions.start(con, dev["id"], kind, id, mode, track_id))

    @api.get("/session")
    def session_state(dev=Depends(device), con=Depends(db)):
        return playing(con, lambda: sessions.get(dev["id"]).state())

    @api.post("/session/next")
    def session_next(dev=Depends(device), con=Depends(db)):
        return playing(con, lambda: sessions.next(dev["id"]))

    @api.post("/session/previous")
    def session_previous(dev=Depends(device), con=Depends(db)):
        return playing(con, lambda: sessions.previous(dev["id"]))

    @api.post("/session/mode")
    def session_mode(mode: str = Body(embed=True), dev=Depends(device), con=Depends(db)):
        return playing(con, lambda: sessions.set_mode(con, dev["id"], mode))

    @api.post("/session/queue")
    def session_queue(track_ids: list[int] = Body(max_length=5000), next: bool = Body(False),
                      dev=Depends(device), con=Depends(db)):
        return playing(con, lambda: sessions.queue(con, dev["id"], track_ids, next))

    @api.get("/session/queue")
    def session_queue_view(dev=Depends(device)):
        try:
            rows = sessions.view(dev["id"])
        except KeyError:
            raise HTTPException(404, "No hay nada sonando")
        return [{"header": item} if state == "header" else {"track": _track(item), "state": state}
                for item, state in rows]

    @api.post("/session/jump")
    def session_jump(track_id: int = Body(embed=True), dev=Depends(device), con=Depends(db)):
        return playing(con, lambda: sessions.jump(dev["id"], track_id))

    @api.post("/session/dequeue")
    def session_dequeue(track_id: int = Body(embed=True), dev=Depends(device), con=Depends(db)):
        return playing(con, lambda: sessions.dequeue(dev["id"], track_id))

    @api.post("/session/listened")
    def session_listened(track_id: int = Body(embed=True), dev=Depends(device), con=Depends(db)):
        playing(con, lambda: sessions.listened(con, dev["id"], track_id))
        return {"ok": True}

    app.include_router(api)
    return app
