import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QApplication, QListWidget, QListWidgetItem,
                               QMainWindow, QSplitter)

from core import colecciones as col
from core.database import conectar
from core.portadas import imagen_artista

TAM = 180

ESTILO = """
QMainWindow, QSplitter { background: #16161A; }
QListWidget { background: #1C1C21; color: #E6E1D8; border: none; outline: none; }
QListWidget::item { padding: 6px; }
QListWidget::item:hover { background: #26262D; }
QListWidget::item:selected { background: #3A2A1A; color: #D9822B; }
"""


def icono(ruta_artista):
    r = imagen_artista(ruta_artista)
    if r and r[0] != "incrustada":
        pm = QPixmap(str(r[1]))
        if not pm.isNull():
            return QIcon(pm.scaled(TAM, TAM, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    vacio = QPixmap(TAM, TAM)
    vacio.fill(QColor("#26262D"))
    return QIcon(vacio)


app = QApplication(sys.argv)
app.setStyleSheet(ESTILO)
con = conectar()

izquierda = QListWidget()
izquierda.setMaximumWidth(240)
izquierda.addItem("Biblioteca")
for c in col.listar(con):
    izquierda.addItem(c["nombre"])

centro = QListWidget()
centro.setViewMode(QListWidget.IconMode)
centro.setIconSize(QSize(TAM, TAM))
centro.setGridSize(QSize(TAM + 24, TAM + 50))
centro.setResizeMode(QListWidget.Adjust)
centro.setMovement(QListWidget.Static)
centro.setWordWrap(True)
for a in con.execute("SELECT nombre, ruta FROM artists ORDER BY nombre"):
    centro.addItem(QListWidgetItem(icono(a["ruta"]), a["nombre"]))

split = QSplitter()
split.addWidget(izquierda)
split.addWidget(centro)
split.setStretchFactor(1, 1)

ventana = QMainWindow()
ventana.setWindowTitle("Vostighard")
ventana.setCentralWidget(split)
ventana.resize(1200, 750)
ventana.show()
sys.exit(app.exec())