class History:
    """Back/forward navigation, like a browser. A location is a tuple such as
    ("artist", 12); visiting a new one clears what was ahead."""

    LIMIT = 100

    def __init__(self):
        self.back = []
        self.forward = []
        self.current = None

    def visit(self, location, replace=False):
        if location == self.current:
            return
        if self.current is not None and not replace:
            self.back.append(self.current)
            del self.back[:-self.LIMIT]
        self.current = location
        self.forward.clear()

    def go_back(self):
        if not self.back:
            return None
        self.forward.append(self.current)
        self.current = self.back.pop()
        return self.current

    def go_forward(self):
        if not self.forward:
            return None
        self.back.append(self.current)
        self.current = self.forward.pop()
        return self.current

    def drop_current(self):
        """Forget the current location (it no longer exists)."""
        self.current = None
