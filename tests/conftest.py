import sys
from pathlib import Path

import pytest

# Para que las pruebas encuentren los paquetes core/, player/, ui/
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.database import conectar  # noqa: E402


@pytest.fixture
def con(tmp_path):
    """Una base vacía, nueva para cada prueba (nunca toca vostighard.db)."""
    return conectar(tmp_path / "prueba.db")


@pytest.fixture
def biblioteca(tmp_path):
    """Una carpeta de música falsa. Los archivos no son audio de verdad:
    el importador usa el nombre del archivo como título."""
    raiz = tmp_path / "Musica"
    archivos = [
        "Pappo/[1971] Pappo's Blues Vol 1/01 - Algo ha cambiado.flac",
        "Pappo/[1971] Pappo's Blues Vol 1/02 - Hansen.flac",
        "Pappo's Blues/(1973) Vol 3/01 - Stratocaster boogie.flac",
        "Spinetta/2006 - Un mañana/CD1/01 - Tema A.flac",
        "Spinetta/2006 - Un mañana/CD2/01 - Tema B.flac",
        "Spinetta/suelto.mp3",
        "Spinetta/Sin año/tapa.jpg",
    ]
    for a in archivos:
        p = raiz / a
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"")
    return raiz
