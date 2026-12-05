import locale

import mpv
from PySide6.QtCore import QObject, Signal

from core import pesos as pw
from core.modos import MODOS, AleatorioDecaimiento, Secuencial

MIN_SEGUNDOS = 30     # cuenta como escuchado si sonó esto (o la mitad, si dura menos)
MAX_FALLOS = 5        # archivos seguidos que no abren antes de detenerse
MAX_HISTORIAL = 200


class Motor(QObject):
    """mpv + modos de reproducción + pesos + cola explícita."""

    tema_cambiado = Signal(object)    # fila del tema que empezó
    posicion = Signal(float, float)   # segundos actuales, duración
    pausa = Signal(bool)
    detenido = Signal()
    error = Signal(str)
    cola_cambiada = Signal()

    # internas: las emite el hilo de mpv y llegan al hilo de la ventana
    _fin = Signal()
    _pos = Signal(float)
    _pausa = Signal(bool)

    def __init__(self, con):
        super().__init__()
        self.con = con
        self.temas = []
        self.cid = None                    # colección (para guardar pesos) o None
        self.nombre_modo = "decaimiento"
        self.modo = None
        self.actual = None
        self.hist = []
        self.hpos = -1
        self.explicita = []                # temas puestos a mano: tienen prioridad sobre el modo
        self.proximo = None                # próximo tema ya sorteado (solo si mostrar_proximo)
        self._max_pos = 0.0
        self._empezo = False
        self._fallos = 0

        # mpv exige el formato numérico "C" (punto decimal). Qt lo cambia al del
        # sistema (es_ES usa coma) al crear la QApplication, y sin esto mpv se cae.
        locale.setlocale(locale.LC_NUMERIC, "C")
        self.player = mpv.MPV(vid="no", idle="yes")
        self._fin.connect(self._al_terminar)
        self._pos.connect(self._al_posicion)
        self._pausa.connect(self._al_pausar)

        @self.player.property_observer("time-pos")
        def _obs_pos(_nombre, valor):
            if valor is not None:
                self._pos.emit(float(valor))

        @self.player.property_observer("pause")
        def _obs_pausa(_nombre, valor):
            self._pausa.emit(bool(valor))

        @self.player.property_observer("idle-active")
        def _obs_idle(_nombre, valor):
            if valor:
                self._fin.emit()

    # ----- órdenes desde la ventana -----

    def reproducir(self, tema, temas, cid=None):
        """Empieza a reproducir 'temas'. Si tema es None, lo elige el modo."""
        self._cerrar_tema(False)
        self.temas = list(temas)
        self.cid = cid
        self._fallos = 0
        self.actual = None
        self.explicita = []
        self.proximo = None
        self._crear_modo()
        if tema is None:
            tema = self.temas[0] if isinstance(self.modo, Secuencial) else self.modo.siguiente()
        self.hist = [tema]
        self.hpos = 0
        self._iniciar(tema)

    def a_continuacion(self, temas):
        """Los temas suenan justo después del actual."""
        temas = list(temas)
        if not temas:
            return
        if self.actual is None or self.modo is None:
            self.reproducir(temas[0], temas, None)
            return
        self.explicita[0:0] = temas
        self.cola_cambiada.emit()

    def agregar_a_cola(self, temas):
        """Los temas suenan después de lo que ya está en la cola."""
        temas = list(temas)
        if not temas:
            return
        if self.actual is None or self.modo is None:
            self.reproducir(temas[0], temas, None)
            return
        self.explicita.extend(temas)
        self.cola_cambiada.emit()

    def quitar_de_cola(self, tema):
        for i, t in enumerate(self.explicita):
            if t["id"] == tema["id"]:
                del self.explicita[i]
                self.cola_cambiada.emit()
                return

    def siguiente(self, completo=False):
        if not self.temas or self.modo is None:
            return
        self._cerrar_tema(completo)
        if self.hpos < len(self.hist) - 1:      # veníamos de "anterior"
            self.hpos += 1
            self._iniciar(self.hist[self.hpos])
            return
        fijar = True
        if self.explicita:
            tema = self.explicita.pop(0)
            fijar = False                       # no altera el lugar del modo secuencial
            self.cola_cambiada.emit()
        elif self.proximo is not None:
            tema, self.proximo = self.proximo, None
        else:
            tema = self._elegir()
        self.hist.append(tema)
        if len(self.hist) > MAX_HISTORIAL:
            del self.hist[0]
        self.hpos = len(self.hist) - 1
        self._iniciar(tema, fijar)

    def anterior(self):
        if self.actual is None:
            return
        pos = self.player.time_pos or 0
        if pos > 3 or self.hpos <= 0:           # pasaron 3 s: reinicia el tema
            self.player.seek(0, reference="absolute")
            return
        self._cerrar_tema(False)
        self.hpos -= 1
        self._iniciar(self.hist[self.hpos])

    def alternar_pausa(self):
        if self.actual is not None:
            self.player.pause = not self.player.pause

    def pausar(self):
        if self.actual is not None:
            self.player.pause = True

    def reanudar(self):
        if self.actual is not None:
            self.player.pause = False

    def ir_a(self, tema, de_cola=False):
        """Salta a un tema (por ejemplo, desde la lista de cola)."""
        if self.modo is None:
            return
        if de_cola:
            self.quitar_de_cola(tema)
        self._cerrar_tema(False)
        if self.proximo is not None and self.proximo["id"] == tema["id"]:
            self.proximo = None
        self.hist.append(tema)
        if len(self.hist) > MAX_HISTORIAL:
            del self.hist[0]
        self.hpos = len(self.hist) - 1
        self._iniciar(tema)

    def buscar(self, segundos):
        if self.actual is not None:
            self.player.seek(segundos, reference="absolute")

    def volumen(self, v):
        self.player.volume = v

    def cambiar_modo(self, nombre):
        self.nombre_modo = nombre
        self.proximo = None
        if self.temas:
            self._crear_modo()
        self._asegurar_proximo()

    def cerrar(self):
        self._cerrar_tema(False)
        self.player.terminate()

    def cola(self):
        """(título del panel, [(tema o texto, estado)]).

        estados: 'pasado', 'actual', 'proximo', 'cola' (puesto a mano), 'encabezado'.
        """
        if self.actual is None or self.modo is None:
            return "Cola", []
        filas = []

        if isinstance(self.modo, Secuencial):
            filas += [(t, "pasado") for t in self.hist[max(0, self.hpos - 3):self.hpos]]
            filas.append((self.actual, "actual"))
            ya = list(self.hist[self.hpos + 1:])[:10]   # lo que ya habías pasado con "anterior"
            filas += [(t, "proximo") for t in ya]
            if self.explicita:
                filas.append(("En cola", "encabezado"))
                filas += [(t, "cola") for t in self.explicita[:20]]
            ids = [t["id"] for t in self.temas]
            n = len(ids)
            if ya and ya[-1]["id"] in ids:
                inicio = ids.index(ya[-1]["id"]) + 1
            else:
                inicio = self.modo.i
            cantidad = min(max(0, 10 - len(ya)), n)
            resto = [self.temas[(inicio + k) % n] for k in range(cantidad)]
            if resto:
                filas.append(("Después", "encabezado"))
                filas += [(t, "proximo") for t in resto]
            return "Cola", filas

        # modos aleatorios
        self._asegurar_proximo()
        arriba = [(t, "proximo") for t in self.hist[self.hpos + 1:]]
        arriba += [(t, "cola") for t in self.explicita[:20]]
        if self.proximo is not None:
            arriba.append((self.proximo, "proximo"))
        if arriba:
            filas.append(("A continuación", "encabezado"))
            filas += arriba
        filas.append(("Historial", "encabezado"))
        filas.append((self.actual, "actual"))
        filas += [(t, "pasado") for t in reversed(self.hist[:self.hpos])][:40]
        return "Cola", filas

    # ----- interno -----

    def _elegir(self):
        tema = self.modo.siguiente()
        if self.actual is not None and len(self.temas) > 1 and tema["id"] == self.actual["id"]:
            tema = self.modo.siguiente()        # evita repetir el mismo tema seguido
        return tema

    def _asegurar_proximo(self):
        if (self.proximo is None and self.modo is not None and self.temas
                and not isinstance(self.modo, Secuencial)):
            self.proximo = self._elegir()

    def _crear_modo(self):
        if self.nombre_modo == "decaimiento":
            pesos = pw.cargar(self.con, self.cid) if self.cid is not None else None
            self.modo = AleatorioDecaimiento(self.temas, pesos=pesos)
        else:
            self.modo = MODOS[self.nombre_modo](self.temas)
        if self.actual is not None:
            self.modo.fijar(self.actual)

    def _iniciar(self, tema, fijar=True):
        self.actual = tema
        self._max_pos = 0.0
        self._empezo = False
        if fijar:
            self.modo.fijar(tema)
        self.player.play(tema["ruta"])
        self.player.pause = False
        self._asegurar_proximo()   # sortea el siguiente apenas empieza este (modos aleatorios)
        self.tema_cambiado.emit(tema)

    def _cerrar_tema(self, completo):
        """Decide si el tema que estaba sonando cuenta como escuchado y actualiza pesos."""
        t = self.actual
        if t is None or self.modo is None:
            return
        if completo:
            escuchado = self._empezo
        else:
            dur = t["duracion"] or 0
            minimo = min(MIN_SEGUNDOS, dur * 0.5) if dur else MIN_SEGUNDOS
            escuchado = self._max_pos >= minimo
        if escuchado:
            self.modo.registrar(t)
            if self.cid is not None and isinstance(self.modo, AleatorioDecaimiento):
                pw.guardar(self.con, self.cid, self.modo.pesos)

    def _al_terminar(self):
        # mpv avisa "idle" cuando se acaba el archivo; se confirma que de verdad no hay nada cargado
        if self.actual is None or not self.player.idle_active:
            return
        if not self._empezo:
            self._fallos += 1
            self.error.emit(f"No se pudo reproducir: {self.actual['ruta']}")
            if self._fallos >= MAX_FALLOS:
                self.actual = None
                self.detenido.emit()
                return
        else:
            self._fallos = 0
        self.siguiente(completo=True)

    def _al_posicion(self, seg):
        if self.actual is None:
            return
        if not self._empezo:
            if seg > 2:        # evento atrasado del tema anterior
                return
            self._empezo = True
        self._max_pos = max(self._max_pos, seg)
        dur = self.player.duration or self.actual["duracion"] or 0
        self.posicion.emit(seg, float(dur))

    def _al_pausar(self, pausado):
        self.pausa.emit(pausado)