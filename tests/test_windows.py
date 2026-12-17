"""What Vostighard does differently on Windows, checked from any system with stand-ins."""
import subprocess
import sys

from player import system_volume
from server import publish


class FakeEndpoint:
    def __init__(self):
        self.level = 0.25

    def GetMasterVolumeLevelScalar(self):
        return self.level

    def SetMasterVolumeLevelScalar(self, value, context):
        self.level = value


def test_windows_system_volume_is_the_default_device_s(monkeypatch):
    endpoint = FakeEndpoint()
    monkeypatch.setattr(system_volume, "WINDOWS", True)
    monkeypatch.setattr(system_volume, "_endpoint", lambda: endpoint)
    assert system_volume.get() == 25
    assert system_volume.set(130)
    assert endpoint.level == 1.0 and system_volume.get() == 100


def test_no_audio_device_on_windows_means_no_system_volume(monkeypatch):
    monkeypatch.setattr(system_volume, "WINDOWS", True)
    monkeypatch.setattr(system_volume, "_endpoint", lambda: None)
    assert system_volume.get() is None
    assert not system_volume.set(50)


def test_tailscale_is_found_where_its_windows_installer_puts_it(monkeypatch, tmp_path):
    exe = tmp_path / "Tailscale" / "tailscale.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"")
    monkeypatch.setattr(publish.shutil, "which", lambda name: None)
    monkeypatch.setattr(publish.sys, "platform", "win32")
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert publish.tailscale() == str(exe)
    assert publish.commands(publish.EASY, None)[0][0] == str(exe)
    monkeypatch.setattr(publish.shutil, "which", lambda name: "/usr/bin/tailscale")
    assert publish.tailscale() == "tailscale"


def test_the_server_starts_from_any_folder(tmp_path):
    from tools.install_server import windows_command
    command = windows_command()
    command[0] = sys.executable   # pythonw would print nowhere
    out = subprocess.run(command[:3] + ["--help"], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert "Servidor de Vostighard" in out.stdout


def test_without_a_console_the_server_writes_a_log(monkeypatch, tmp_path):
    from core import paths
    from server.__main__ import log_to_file
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setattr(sys, "stdout", None)
    log_to_file()
    print("hola", file=sys.stderr)
    sys.stderr.close()
    assert (tmp_path / "server.log").read_text(encoding="utf-8") == "hola\n"


def test_output_format_comes_from_mpv():
    from player.engine import Engine

    class FakeMpv:
        audio_out_params = {"samplerate": 48000, "format": "s16"}

    engine = Engine.__new__(Engine)
    engine.player = FakeMpv()
    assert engine.output_formats() == [(48000, "s16")]
    FakeMpv.audio_out_params = None
    assert engine.output_formats() == []


def test_the_windows_program_s_self_check(tmp_path):
    from pathlib import Path
    entry = Path(__file__).resolve().parent.parent / "vostighard_windows.py"
    out = tmp_path / "check.txt"
    done = subprocess.run([sys.executable, str(entry), "check", str(out)], capture_output=True, timeout=120)
    assert done.returncode == 0, out.read_text(encoding="utf-8")
    assert out.read_text(encoding="utf-8").startswith("ok mpv")


def test_windows_media_buttons_reach_the_player(tmp_path):
    from player.smtc import Smtc
    controls = Smtc()   # without Windows it stays off and says why
    got = []
    for name in ("play", "pause", "next", "previous"):
        getattr(controls, name).connect(lambda name=name: got.append(name))
    for button in ("PLAY", "PAUSE", "NEXT", "PREVIOUS", "STOP", "FAST_FORWARD"):
        controls.pressed(button)
    assert got == ["play", "pause", "next", "previous", "pause"]
    # on Windows, with media support, this goes to the real controls
    track = {"id": 1, "title": "Muchacha", "artist": "Almendra", "album": "Almendra",
             "album_id": 1, "album_path": str(tmp_path)}
    controls.update_track(track)
    controls.update_paused(True)
    controls.stop()
    if sys.platform != "win32":
        assert controls.controls is None and controls.error is not None


def test_a_windows_n_edition_is_told_what_is_missing():
    from player.smtc import explain
    class WindowsError(OSError):   # what Windows raises: OSError with its code in winerror
        winerror = -2147024770
    error = WindowsError("No se puede encontrar el módulo especificado")
    assert "Media Feature Pack" in explain(error)
    other = OSError("otra cosa")
    assert explain(other) is other


def test_the_installer_gets_the_version_and_the_built_program():
    from core import __version__
    from tools import build_windows
    command = build_windows.installer_command("ISCC", icon="x.ico")
    assert f"/DAppVersion={__version__}" in command
    assert any(a.startswith("/DSourceDir=") and a.endswith("Vostighard") for a in command)
    assert command[-1].endswith("vostighard.iss")
    script = build_windows.SCRIPT.read_text(encoding="utf-8")
    # no administrator, and the program apart from the user's data (core.paths.data_dir)
    assert "PrivilegesRequired=lowest" in script
    assert r"{localappdata}\Programs\Vostighard" in script
    # the server is started the same way tools.install_server does it
    assert '"Vostighard Servidor"' in script and "server --port 8765" in script
