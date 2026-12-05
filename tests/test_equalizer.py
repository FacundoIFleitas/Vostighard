from player.equalizer import BANDS, CUSTOM, FLAT, PRESETS, decode, encode, filter_graph, preamp, preset_of


def test_flat_means_no_filter():
    assert filter_graph(FLAT) == ""


def test_graph_lowers_preamp_by_the_biggest_boost_and_skips_flat_bands():
    gains = (6, 0, 0, 0, 0, -3.5, 0, 0, 0, 0)
    assert preamp(gains) == -6
    assert filter_graph(gains) == ("@eq:lavfi=[volume=-6.0dB,equalizer=f=31:t=o:w=1:g=6.0,"
                                   "equalizer=f=1000:t=o:w=1:g=-3.5]")


def test_cuts_only_need_no_preamp_and_gains_are_clamped():
    assert filter_graph((-20,) + (0,) * 9) == "@eq:lavfi=[equalizer=f=31:t=o:w=1:g=-12.0]"


def test_presets_and_settings_round_trip():
    assert all(len(v) == len(BANDS) for v in PRESETS.values())
    assert preset_of(PRESETS["Rock"]) == "Rock"
    assert preset_of((1,) * 10) == CUSTOM
    assert decode(encode(PRESETS["Voces"])) == tuple(float(g) for g in PRESETS["Voces"])
    assert decode("basura") == FLAT and decode("1,2") == FLAT
