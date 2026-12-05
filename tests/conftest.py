import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import connect  # noqa: E402


@pytest.fixture
def con(tmp_path):
    return connect(tmp_path / "test.db")


@pytest.fixture
def library(tmp_path):
    """Fake music folder. Files are empty, so the importer uses file names as titles."""
    root = tmp_path / "Musica"
    files = [
        "Pappo/[1971] Pappo's Blues Vol 1/01 - Algo ha cambiado.flac",
        "Pappo/[1971] Pappo's Blues Vol 1/02 - Hansen.flac",
        "Pappo's Blues/(1973) Vol 3/01 - Stratocaster boogie.flac",
        "Spinetta/2006 - Un mañana/CD1/01 - Tema A.flac",
        "Spinetta/2006 - Un mañana/CD2/01 - Tema B.flac",
        "Spinetta/suelto.mp3",
        "Spinetta/Sin año/tapa.jpg",
    ]
    for f in files:
        p = root / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"")
    return root
