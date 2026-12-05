from PySide6.QtCore import QThread, Signal

from core.database import connect
from core.importer import import_library


class Cancelled(Exception):
    pass


class LibrarySync(QThread):
    """Runs import_library on its own thread and its own database connection."""

    progress = Signal(int, int)
    synced = Signal(dict)
    failed = Signal(str)

    def __init__(self, db_path, root):
        super().__init__()
        self.db_path, self.root = db_path, root

    def run(self):
        try:
            con = connect(self.db_path)
            try:
                # The app owns one folder: whatever is outside it no longer belongs to the library.
                result = import_library(con, self.root, self._report, prune_outside=True)
            finally:
                con.close()
        except Cancelled:
            return
        except Exception as e:
            self.failed.emit(str(e))
            return
        self.synced.emit(result)

    def _report(self, done, total):
        if self.isInterruptionRequested():
            raise Cancelled
        self.progress.emit(done, total)
