from ui.history import History


def test_back_and_forward_like_a_browser():
    h = History()
    for loc in [("library",), ("artist", 1), ("album", 5)]:
        h.visit(loc)
    h.visit(("album", 5))                      # same place: no new step
    assert h.go_back() == ("artist", 1)
    assert h.go_back() == ("library",)
    assert h.go_back() is None
    assert h.go_forward() == ("artist", 1)
    h.visit(("collection", 3))                 # a new place clears what was ahead
    assert h.go_forward() is None
    assert h.go_back() == ("artist", 1)


def test_replace_and_limit():
    h = History()
    h.visit(("library",))
    h.visit(("search", "al"))
    h.visit(("search", "alme"), replace=True)
    assert h.go_back() == ("library",)
    h.LIMIT = 3
    for i in range(10):
        h.visit(("artist", i))
    assert len(h.back) == 3
