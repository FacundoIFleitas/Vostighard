from player.audio_output import describe, file_format


def test_describe_flac_without_resampling():
    assert describe("flac", 48000, 24, [(48000, "S16_LE")]) == ("FLAC · 48 kHz · 24 bits", None)


def test_describe_warns_when_the_device_runs_at_another_rate():
    assert describe("flac", 44100, 16, [(48000, "S16_LE")]) == ("FLAC · 44,1 kHz · 16 bits", "remuestreado a 48 kHz")


def test_describe_without_device_info_does_not_warn():
    assert describe("mp3", 32000, None, []) == ("MP3 · 32 kHz", None)


def test_file_format_of_an_unreadable_file(tmp_path):
    broken = tmp_path / "x.flac"
    broken.write_bytes(b"")
    assert file_format(broken) == ("flac", None, None)
