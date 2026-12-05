"""Barra de reproducción (abajo) y atajos de teclado / teclas de medios."""
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from core.portadas import imagen_album
from player.motor import Motor
from ui.estilo import fmt_duracion
from ui.widgets import Deslizador

try:
    from player.mpris import Mpris
except ImportError:
    Mpris = None


class BarraMixin:
    """Métodos de la ventana que arman y actualizan la barra de reproducción."""

    def _crear_barra(self):
        ajustes = QSettings("Vostighard", "Vostighard")
        self.motor = Motor(self.con)
        self.cover_id = None
        self.cover_vacio = QPixmap(60, 60)
        self.cover_vacio.fill(QColor("#26262D"))

        barra = QWidget()
        barra.setObjectName("barra")
        barra.setFixedHeight(88)
        lay = QHBoxLayout(barra)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(16)

        # izquierda: portada y títulos
        self.np_cover = QLabel()
        self.np_cover.setFixedSize(60, 60)
        self.np_cover.setPixmap(self.cover_vacio)
        self.np_titulo = QLabel("Nada sonando")
        self.np_titulo.setObjectName("np_titulo")
        self.np_titulo.setMinimumWidth(1)
        self.np_sub = QLabel("")
        self.np_sub.setObjectName("np_sub")
        self.np_sub.setMinimumWidth(1)
        textos = QVBoxLayout()
        textos.addStretch()
        textos.addWidget(self.np_titulo)
        textos.addWidget(self.np_sub)
        textos.addStretch()
        izq = QWidget()
        izq.setFixedWidth(330)
        li = QHBoxLayout(izq)
        li.setContentsMargins(0, 0, 0, 0)
        li.addWidget(self.np_cover)
        li.addLayout(textos)
        lay.addWidget(izq)

        # centro: controles y progreso
        self.b_ant = QPushButton("◀◀")
        self.b_ant.setObjectName("ctl")
        self.b_play = QPushButton("▶")
        self.b_play.setObjectName("play")
        self.b_sig = QPushButton("▶▶")
        self.b_sig.setObjectName("ctl")
        controles = QHBoxLayout()
        controles.addStretch()
        for b in (self.b_ant, self.b_play, self.b_sig):
            controles.addWidget(b)
        controles.addStretch()
        self.t_actual = QLabel("0:00")
        self.t_actual.setObjectName("tiempo")
        self.t_total = QLabel("0:00")
        self.t_total.setObjectName("tiempo")
        self.progreso = Deslizador(Qt.Horizontal)
        self.progreso.setRange(0, 0)
        fila_prog = QHBoxLayout()
        fila_prog.addWidget(self.t_actual)
        fila_prog.addWidget(self.progreso, 1)
        fila_prog.addWidget(self.t_total)
        centro = QVBoxLayout()
        centro.addLayout(controles)
        centro.addLayout(fila_prog)
        lay.addLayout(centro, 1)

        # derecha: modo y volumen
        self.combo_modo = QComboBox()
        for texto, clave in (("Decaimiento", "decaimiento"),
                             ("Aleatorio", "aleatorio"),
                             ("Secuencial", "secuencial")):
            self.combo_modo.addItem(texto, clave)
        self.vol = Deslizador(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setFixedWidth(110)
        self.vol_txt = QLabel()
        self.vol_txt.setObjectName("tiempo")
        self.vol_txt.setFixedWidth(30)
        fila_vol = QHBoxLayout()
        fila_vol.addWidget(QLabel("Vol"))
        fila_vol.addWidget(self.vol)
        fila_vol.addWidget(self.vol_txt)
        der = QVBoxLayout()
        self.b_cola = QPushButton("☰ Cola")
        self.b_cola.setObjectName("ctl")
        self.b_cola.setCheckable(True)
        self.b_cola.setFocusPolicy(Qt.NoFocus)
        fila_modo = QHBoxLayout()
        fila_modo.addWidget(self.combo_modo, 1)
        fila_modo.addWidget(self.b_cola)
        der.addLayout(fila_modo)
        der.addLayout(fila_vol)
        lay.addLayout(der)

        # conexiones
        self.b_ant.clicked.connect(lambda: self.motor.anterior())
        self.b_play.clicked.connect(lambda: self.motor.alternar_pausa())
        self.b_sig.clicked.connect(lambda: self.motor.siguiente())
        self.combo_modo.currentIndexChanged.connect(
            lambda _i: self.motor.cambiar_modo(self.combo_modo.currentData()))
        self.progreso.soltado.connect(self.motor.buscar)
        self.progreso.valueChanged.connect(self._mover_tiempo)
        self.motor.tema_cambiado.connect(self._ahora_suena)
        self.motor.posicion.connect(self._al_posicion)
        self.motor.pausa.connect(lambda p: self.b_play.setText("▶" if p else "❚❚"))
        self.motor.detenido.connect(self._nada_suena)
        self.motor.error.connect(self.np_sub.setText)

        v0 = int(ajustes.value("volumen", 100))
        self.vol.setValue(v0)
        self.vol_txt.setText(str(v0))
        self.motor.volumen(v0)
        self.vol.valueChanged.connect(self._cambiar_volumen)
        for w in (self.b_ant, self.b_play, self.b_sig, self.combo_modo):
            w.setFocusPolicy(Qt.NoFocus)
        return barra

    def _ahora_suena(self, t):
        self.np_titulo.setText(t["titulo"])
        self.np_titulo.setToolTip(t["titulo"])
        self.np_sub.setText(f"{t['artista']} — {t['album']}")
        self.b_play.setText("❚❚")
        self.t_actual.setText("0:00")
        self.t_total.setText(fmt_duracion(t["duracion"]) or "0:00")
        if not self.progreso.arrastrando:
            self.progreso.setRange(0, int(t["duracion"] or 0))
            self.progreso.setValue(0)
        aid = t["album_id"]
        self.cover_id = aid
        self.np_cover.setPixmap(self.cover_vacio)
        self.portadas.pedir(
            f"album:{aid}",
            lambda: imagen_album(t["album_ruta"]),
            lambda pm, aid=aid: self._poner_cover(aid, pm),
        )

    def _poner_cover(self, aid, pm):
        if aid != self.cover_id:
            return  # llegó tarde: ya suena otro disco
        if pm is None:
            self.np_cover.setPixmap(self.cover_vacio)
        else:
            self.np_cover.setPixmap(pm.scaled(60, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _nada_suena(self):
        self.np_titulo.setText("Nada sonando")
        self.np_sub.setText("")
        self.np_cover.setPixmap(self.cover_vacio)
        self.b_play.setText("▶")
        self.progreso.setRange(0, 0)

    def _al_posicion(self, seg, dur):
        if self.progreso.arrastrando:
            return
        self.progreso.setRange(0, int(dur))
        self.progreso.setValue(int(seg))
        self.t_actual.setText(fmt_duracion(seg) or "0:00")
        self.t_total.setText(fmt_duracion(dur) or "0:00")

    def _mover_tiempo(self, v):
        if self.progreso.arrastrando:
            self.t_actual.setText(fmt_duracion(v) or "0:00")

    def _cambiar_volumen(self, v):
        self.vol_txt.setText(str(v))
        self.motor.volumen(v)
        QSettings("Vostighard", "Vostighard").setValue("volumen", v)

    def _crear_atajos(self):
        QShortcut(QKeySequence(Qt.Key_Space), self,
                  activated=lambda: self.motor.alternar_pausa())

        self.mpris = Mpris() if Mpris is not None else None
        if self.mpris is None:
            print("Teclas de medios desactivadas: falta 'pip install dbus-next'")
            return
        m = self.motor
        self.mpris.alternar.connect(m.alternar_pausa)
        self.mpris.pausar.connect(m.pausar)
        self.mpris.reanudar.connect(m.reanudar)
        self.mpris.siguiente.connect(lambda: m.siguiente())
        self.mpris.anterior.connect(lambda: m.anterior())
        m.tema_cambiado.connect(self.mpris.actualizar_tema)
        m.pausa.connect(self.mpris.actualizar_pausa)
        m.detenido.connect(self.mpris.detener)
