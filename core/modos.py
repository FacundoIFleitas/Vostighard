import random

DECAY = 0.5        # el peso se multiplica por esto cuando suena el tema
PISO = 0.2         # probabilidad mínima = PISO * (1 / cantidad de temas)
RECOVERY = 1.05    # los demás recuperan peso de a poco (1.0 = sin recuperación)


class Modo:
    """Base de todos los modos. Recibe la lista de temas y decide cuál suena."""

    def __init__(self, temas):
        self.temas = list(temas)

    def siguiente(self):
        raise NotImplementedError

    def registrar(self, tema):
        """Se llama cuando un tema se escuchó. Los modos simples no hacen nada."""

    def fijar(self, tema):
        """Avisa que 'tema' está sonando (para que 'secuencial' siga desde ahí)."""


class Secuencial(Modo):
    def __init__(self, temas):
        super().__init__(temas)
        self.i = 0

    def siguiente(self):
        tema = self.temas[self.i % len(self.temas)]
        self.i += 1
        return tema

    def fijar(self, tema):
        for n, t in enumerate(self.temas):
            if t["id"] == tema["id"]:
                self.i = n + 1
                return


class AleatorioPuro(Modo):
    def siguiente(self):
        return random.choice(self.temas)


class AleatorioDecaimiento(Modo):
    def __init__(self, temas, pesos=None):
        super().__init__(temas)
        # pesos: dict {id_del_tema: peso}. Si no se pasa, todos arrancan en 1.0
        self.pesos = {t["id"]: 1.0 for t in self.temas}
        if pesos:
            self.pesos.update({k: v for k, v in pesos.items() if k in self.pesos})

    def probabilidades(self):
        total = sum(self.pesos.values())
        return {tid: p / total for tid, p in self.pesos.items()}

    def siguiente(self):
        pesos = [self.pesos[t["id"]] for t in self.temas]
        return random.choices(self.temas, weights=pesos, k=1)[0]

    def _peso_minimo(self):
        # Peso mínimo para que, con todos los demás en 1.0,
        # la probabilidad del tema sea PISO * (1/n).
        n = len(self.temas)
        if n <= 1:
            return 1.0
        objetivo = PISO / n
        return objetivo * (n - 1) / (1 - objetivo)

    def registrar(self, tema):
        tid = tema["id"]
        minimo = self._peso_minimo()
        self.pesos[tid] = max(self.pesos[tid] * DECAY, minimo)
        for otro in self.pesos:
            if otro != tid:
                self.pesos[otro] = min(self.pesos[otro] * RECOVERY, 1.0)


MODOS = {
    "secuencial": Secuencial,
    "aleatorio": AleatorioPuro,
    "decaimiento": AleatorioDecaimiento,
}