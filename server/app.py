import secrets
import shutil
import sqlite3
import threading
import time
from pathlib import Path

from fastapi import APIRouter, Body, Cookie, Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, Response

from core import __version__
from core import collection as col
from core import folders as fo
from core import loudness
from core.database import connect
from core.search import search
from core import sources, stats
from core.sources import tracks_by_ids
from server import API_VERSION, devices
from server.covers import CACHE_DIR, thumbnail
from server.desktop import Desktop, DesktopClosed, DesktopError
from server.guard import FailedKeys, client_address
from server.jam import PAGE, Jam, JamOver
from server.jam_upload import UploadRefused, check_size, receive
from server.sessions import SessionError, Sessions

MEDIA_TYPES = {
    ".flac": "audio/flac", ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".opus": "audio/ogg",
    ".m4a": "audio/mp4", ".wav": "audio/wav", ".ape": "audio/x-ape", ".wv": "audio/x-wavpack",
}


JAM_SEARCH_ROWS = 60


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


def create_app(db_path, cover_cache=CACHE_DIR, desktop=None):
    connect(db_path).close()   # creates or migrates the schema once

    def db():
        con = open_db(db_path)
        try:
            yield con
        finally:
            con.close()

    failed_keys = FailedKeys()

    def device(request: Request, con=Depends(db)):
        address = client_address(request)
        if failed_keys.blocked(address):
            raise HTTPException(429, "Demasiados intentos: probá más tarde")
        auth = request.headers.get("authorization", "")
        found = devices.check(con, auth[7:] if auth.lower().startswith("bearer ") else "")
        if found is None:
            failed_keys.failed(address)
            raise HTTPException(401, "Dispositivo no vinculado")
        return found

    def owner(dev=Depends(device)):
        """Editing collections and controlling the PC are not for guests."""
        if dev["guest"]:
            raise HTTPException(403, "Este celular es invitado: solo puede escuchar")
        return dev

    app = FastAPI(title="Vostighard", docs_url=None, redoc_url=None, openapi_url=None)
    sessions = Sessions()
    desktop = desktop or Desktop()
    jam = Jam(desktop)
    failed_jams = FailedKeys()   # apart: an old link must not lock out the phones of that house
    jam_search = threading.Lock()   # one at a time: guests typing must not slow the jam's clock down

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

    def original_file(con, track_id):
        return file_of(col.track(con, track_id))

    def file_of(t):
        if t is None or not Path(t["path"]).is_file():
            raise HTTPException(404, "No se encuentra el archivo")
        path = Path(t["path"])
        return FileResponse(path, media_type=MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"))

    @app.get("/api/v1/info")
    def info():
        return {"app": "vostighard", "version": __version__, "api": API_VERSION}

    api = APIRouter(prefix="/api/v1", dependencies=[Depends(device)])

    @api.get("/me")
    def me(dev=Depends(device), con=Depends(db)):
        devices.seen(con, dev["id"])
        return {"device": dev["name"], "guest": bool(dev["guest"])}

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

    # ----- editing collections -----

    def tell_desktop(collection_id=None):
        """If Vostighard is open on the PC, it shows the change at once."""
        try:
            desktop.call("collections_changed", {"id": collection_id})
        except (DesktopClosed, DesktopError):
            pass

    def validated(con, ref):
        kind, item_id = ref.get("kind"), ref.get("id")
        if kind not in col.KINDS or not isinstance(item_id, int) or not col.tracks_of(con, kind, item_id):
            raise HTTPException(400, "No existe lo que querés agregar")
        return kind, item_id

    def existing(con, collection_id):
        row = con.execute("SELECT name FROM collections WHERE id = ?", (collection_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "No existe esa colección")
        return row["name"]

    @api.post("/collections", dependencies=[Depends(owner)])
    def new_collection(name: str = Body(embed=True, max_length=100), con=Depends(db)):
        name = name.strip()
        if not name:
            raise HTTPException(400, "Poné un nombre")
        collection_id = col.create(con, name)
        tell_desktop()
        return {"id": collection_id, "name": name}

    @api.post("/collections/{collection_id}/check", dependencies=[Depends(owner)])
    def check_adding(collection_id: int, refs: list[dict] = Body(embed=True, max_length=500), con=Depends(db)):
        """What adding refs would repeat, so the phone can ask like the desktop does."""
        existing(con, collection_id)
        refs = [validated(con, r) for r in refs]
        adding, already, same_name = col.overlap(con, collection_id, refs)
        return {"adding": len(adding), "already": len(already), "same_name": len(same_name),
                "direct": all(col.is_direct(con, collection_id, *r) for r in refs),
                "nothing_new": not col.missing_refs(con, collection_id, refs)}

    @api.post("/collections/{collection_id}/add", dependencies=[Depends(owner)])
    def add_to_collection(collection_id: int, refs: list[dict] = Body(max_length=500),
                          skip_repeated: bool = Body(False), con=Depends(db)):
        name = existing(con, collection_id)
        added = col.add_refs(con, collection_id, [validated(con, r) for r in refs], skip_repeated)
        tell_desktop(collection_id)
        return {"added": added, "name": name}

    @api.post("/collections/{collection_id}/take_out", dependencies=[Depends(owner)])
    def take_out_of_collection(collection_id: int, kind: str = Body(), id: int = Body(), con=Depends(db)):
        name = existing(con, collection_id)
        if kind not in col.KINDS:
            raise HTTPException(400, "No existe eso")
        col.take_out(con, collection_id, kind, id)
        con.commit()
        tell_desktop(collection_id)
        return {"name": name}

    @api.post("/collections/{collection_id}/include", dependencies=[Depends(owner)])
    def include_in_collection(collection_id: int, kind: str = Body(), id: int = Body(), con=Depends(db)):
        """Undo taking out an album or track that is in the collection through its artist or album."""
        name = existing(con, collection_id)
        col.include(con, collection_id, kind, id)
        tell_desktop(collection_id)
        return {"name": name}

    @api.get("/most_played")
    def most_played(con=Depends(db)):
        tracks = sources.most_played(con)
        plays = stats.of_tracks(con, [t["id"] for t in tracks])
        return [{"track": _track(t), "plays": plays[t["id"]][0]} for t in tracks]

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
        return original_file(con, track_id)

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
        playing(con, lambda: sessions.listened(con, dev["id"], track_id, record=not dev["guest"]))
        return {"ok": True}

    # ----- remote control of the desktop app -----

    def pc(con, name, args=None):
        """A command for the desktop app; replies with what the PC is playing."""
        try:
            state = desktop.call(name, args)
        except DesktopClosed:
            raise HTTPException(503, "La PC no tiene Vostighard abierto")
        except DesktopError as e:
            raise HTTPException(400, str(e))
        if "rows" in state:
            return state
        for private in ("jam", "heard", "at", "next_id"):
            state.pop(private, None)
        t = state.pop("lent_track", None) or (state.get("track_id") and col.track(con, state["track_id"]))
        return {**state, "track": _track(t) if t else None}

    @api.get("/remote", dependencies=[Depends(owner)])
    def remote_state(con=Depends(db)):
        return pc(con, "state")

    @api.post("/remote/open", dependencies=[Depends(owner)])
    def remote_open():
        try:
            desktop.open()
        except DesktopError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @api.post("/remote/play", dependencies=[Depends(owner)])
    def remote_play(kind: str = Body(), id: int = Body(), mode: str | None = Body(None),
                    track_id: int | None = Body(None), con=Depends(db)):
        return pc(con, "play", {"kind": kind, "id": id, "mode": mode, "track_id": track_id})

    def simple(command):
        def endpoint(con=Depends(db)):
            return pc(con, command)
        return endpoint

    for command in ("toggle", "pause", "resume", "next", "previous"):
        api.add_api_route(f"/remote/{command}", simple(command), methods=["POST"], dependencies=[Depends(owner)])

    @api.post("/remote/seek", dependencies=[Depends(owner)])
    def remote_seek(seconds: float = Body(embed=True), con=Depends(db)):
        return pc(con, "seek", {"seconds": seconds})

    @api.post("/remote/mode", dependencies=[Depends(owner)])
    def remote_mode(mode: str = Body(embed=True), con=Depends(db)):
        return pc(con, "mode", {"mode": mode})

    @api.post("/remote/queue", dependencies=[Depends(owner)])
    def remote_queue(track_ids: list[int] = Body(max_length=5000), next: bool = Body(False), con=Depends(db)):
        return pc(con, "queue", {"track_ids": track_ids, "next": next})

    @api.get("/remote/queue", dependencies=[Depends(owner)])
    def remote_queue_view(con=Depends(db)):
        rows = pc(con, "view")["rows"]
        tracks = {t["id"]: t for t in tracks_by_ids(con, [r["track_id"] for r in rows if "track_id" in r])}
        return [{"header": r["header"]} if "header" in r else {"track": _track(tracks[r["track_id"]]), "state": r["state"]}
                for r in rows if "header" in r or r["track_id"] in tracks]

    @api.post("/remote/jump", dependencies=[Depends(owner)])
    def remote_jump(track_id: int = Body(embed=True), con=Depends(db)):
        return pc(con, "jump", {"track_id": track_id})

    @api.post("/remote/dequeue", dependencies=[Depends(owner)])
    def remote_dequeue(track_id: int = Body(embed=True), con=Depends(db)):
        return pc(con, "dequeue", {"track_id": track_id})

    @api.post("/remote/volume", dependencies=[Depends(owner)])
    def remote_volume(value: int = Body(embed=True, ge=0, le=100), con=Depends(db)):
        return pc(con, "volume", {"value": value})

    @api.post("/remote/bit_perfect", dependencies=[Depends(owner)])
    def remote_bit_perfect(on: bool = Body(embed=True), con=Depends(db)):
        return pc(con, "bit_perfect", {"on": on})

    # ----- moving what plays between this phone and the PC -----

    @api.post("/handoff/to_pc", dependencies=[Depends(owner)])
    def handoff_to_pc(position: float = Body(0.0), playing: bool = Body(True), dev=Depends(device), con=Depends(db)):
        """What this phone plays continues on the PC: same pool, mode, queue, track and second."""
        try:
            snap = sessions.snapshot(dev["id"])
        except KeyError:
            raise HTTPException(404, "No hay nada sonando en el celular")
        if snap["track_id"] is None:
            raise HTTPException(400, "No hay nada sonando en el celular")
        return pc(con, "play", {"kind": "tracks", "track_ids": snap["track_ids"], "track_id": snap["track_id"],
                                "mode": snap["mode"], "queue_ids": snap["queue_ids"], "position": max(0.0, position),
                                "paused": not playing, "collection_id": snap["collection_id"]})

    @api.post("/handoff/to_phone", dependencies=[Depends(owner)])
    def handoff_to_phone(dev=Depends(device), con=Depends(db)):
        """What the PC plays continues on this phone; the PC pauses."""
        snap = pc(con, "snapshot")
        first = snap["track_id"] and col.track(con, snap["track_id"])
        if not first:
            raise HTTPException(400, "No hay nada sonando en la PC")
        state = sessions.start_pool(con, dev["id"], tracks_by_ids(con, snap["track_ids"]), snap["collection_id"],
                                    snap["mode"], first, tracks_by_ids(con, snap["queue_ids"]))
        try:
            desktop.call("pause")
        except (DesktopClosed, DesktopError):
            pass
        source = ({"kind": "collection", "id": snap["collection_id"]} if snap["collection_id"]
                  else {"kind": "album", "id": first["album_id"]})
        return {"session": {**state, "current": _playable(con, state["current"]),
                            "next": state["next"] and _playable(con, state["next"])},
                "position": snap["position"], "playing": not snap["paused"], "source": source}

    # ----- jam: guests with the link, in a browser -----

    def jam_call(request, call):
        address = client_address(request)
        if failed_jams.blocked(address):
            raise HTTPException(429, "Demasiados intentos: probá más tarde")
        try:
            return call()
        except JamOver:
            failed_jams.failed(address)
            raise HTTPException(404, "La jam terminó")
        except (DesktopClosed, DesktopError):
            raise HTTPException(503, "La PC de la jam no responde")

    def jam_guest(key: str, request: Request, guest: str | None = Cookie(None)):
        """The token of somebody who entered this jam."""
        if jam_call(request, lambda: jam.guest(key, guest)) is None:
            raise HTTPException(401, "Entrá a la jam primero")
        return guest

    def jam_order(request, key, name, args):
        def run():
            try:
                return jam.order(key, name, args)
            except DesktopError as e:
                raise HTTPException(400, str(e))
        return jam_call(request, run)

    @app.get("/jam/{key}", response_class=HTMLResponse)
    def jam_page(key: str):
        """The same page for any key: it finds out by itself whether the jam is on."""
        nonce = secrets.token_urlsafe(16)
        return HTMLResponse(PAGE.read_text(encoding="utf-8").replace("{{nonce}}", nonce), headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex",
            "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                                       "img-src 'self'; media-src 'self'; connect-src 'self'; "
                                       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})

    @app.get("/jam/{key}/clock")
    async def jam_clock():
        """Nothing else here: the quicker the answer, the better a guest knows this clock."""
        return {"now": time.monotonic()}

    @app.get("/jam/{key}/state")
    def jam_state(key: str, request: Request, guest: str | None = Cookie(None), con=Depends(db)):
        state = jam_call(request, lambda: jam.state(key, guest))
        me = guest and next((p for p in state["people"] if p["token"] == guest), None)
        ids = {i for i in (state["track_id"], state["next_id"], *(q["track_id"] for q in state["queue"])) if i}
        tracks = {t["id"]: _track(t) for t in [*tracks_by_ids(con, ids), *state["lent"]]}
        return {"track": tracks.get(state["track_id"]), "next": tracks.get(state["next_id"]),
                "position": state["heard"], "at": state["at"], "paused": state["paused"],
                "me": me["name"] if me else None, "by": state["by"], "control": state["control"],
                "lending": state["lending"],
                "people": [p["name"] for p in state["people"] if p["here"]],
                "queue": [{"track": tracks[q["track_id"]], "by": q["by"],
                           "mine": q["entry"] if me and q["person"] == me["id"] else None}
                          for q in state["queue"] if q["track_id"] in tracks]}

    @app.post("/jam/{key}/join")
    def jam_join(key: str, request: Request, response: Response, name: str = Body(embed=True, max_length=100)):
        person = jam_order(request, key, "jam_join", {"name": name})
        # a cookie and not a header: the audio element has to send it too
        response.set_cookie("guest", person["token"], path=f"/jam/{key}", httponly=True, samesite="strict",
                            secure="x-forwarded-for" in request.headers)   # through Tailscale: HTTPS
        return {"name": person["name"]}

    @app.get("/jam/{key}/search", dependencies=[Depends(jam_guest)])
    def jam_find(q: str = Query(max_length=200), con=Depends(db)):
        with jam_search:
            tracks = search(con, q)[2]
        return [_track(t) for t in tracks[:JAM_SEARCH_ROWS]]

    @app.post("/jam/{key}/queue")
    def jam_add(key: str, request: Request, track_id: int = Body(embed=True), guest=Depends(jam_guest)):
        jam_order(request, key, "jam_add", {"token": guest, "track_id": track_id})
        return {"ok": True}

    sending = set()   # guests with an upload under way

    @app.post("/jam/{key}/lend")
    async def jam_lend(key: str, request: Request, guest=Depends(jam_guest)):
        """A track of the guest's own library: it goes to the queue when it has arrived whole."""
        state = await run_in_threadpool(jam_call, request, lambda: jam.state(key, guest))
        if not state["lending"]:
            raise HTTPException(400, "En esta jam no se pueden sumar temas de otra biblioteca")
        if guest in sending:
            raise HTTPException(400, "Esperá a que termine de llegar el tema anterior")
        sending.add(guest)
        path = None
        try:
            length = request.headers.get("content-length", "")
            length = int(length) if length.isdecimal() else None
            check_size(length, state["folder"])
            path, names = await receive(request.stream(), length, state["folder"])
            await run_in_threadpool(jam_order, request, key, "jam_lend", {"token": guest, "path": str(path), **names})
        except UploadRefused as e:
            raise HTTPException(400, str(e))
        except HTTPException:
            if path is not None:
                shutil.rmtree(path.parent, ignore_errors=True)
            raise
        finally:
            sending.discard(guest)
        return {"ok": True}

    @app.post("/jam/{key}/take_out")
    def jam_take_out(key: str, request: Request, entry: int = Body(embed=True), guest=Depends(jam_guest)):
        jam_order(request, key, "jam_take_out", {"token": guest, "entry": entry})
        return {"ok": True}

    @app.post("/jam/{key}/control")
    def jam_control(key: str, request: Request, action: str = Body(embed=True, max_length=20), guest=Depends(jam_guest)):
        jam_order(request, key, "jam_control", {"token": guest, "action": action})
        return {"ok": True}

    @app.get("/jam/{key}/tracks/{track_id}", dependencies=[Depends(jam_guest)])
    def jam_stream(key: str, track_id: int, request: Request, con=Depends(db)):
        if not jam_call(request, lambda: jam.allows(key, track_id)):
            raise HTTPException(403, "Ese tema no está sonando en la jam")
        return file_of(jam.lent(track_id) or col.track(con, track_id))

    @app.get("/jam/{key}/cover/{track_id}")
    def jam_cover(key: str, track_id: int, request: Request, con=Depends(db)):
        if not jam_call(request, lambda: jam.allows(key, track_id)):
            raise HTTPException(403, "Ese tema no está sonando en la jam")
        t = jam.lent(track_id) or col.track(con, track_id)
        data = thumbnail("album", {"path": t["album_path"]}, 640, cover_cache) if t is not None else None
        if data is None:
            raise HTTPException(404, "Sin imagen")
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    app.include_router(api)
    return app
