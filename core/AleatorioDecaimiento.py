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
        # El peso mínimo se calcula para que, con todos los demás en 1.0,
        # la probabilidad del tema sea PISO * (1/n).
        n = len(self.temas)
        if n <= 1:
            return 1.0
        objetivo = PISO / n                      # probabilidad mínima buscada
        return objetivo * (n - 1) / (1 - objetivo)

    def registrar(self, tema):
        tid = tema["id"]
        minimo = self._peso_minimo()
        self.pesos[tid] = max(self.pesos[tid] * DECAY, minimo)
        for otro in self.pesos:
            if otro != tid:
                self.pesos[otro] = min(self.pesos[otro] * RECOVERY, 1.0)