class SimulationEngine:
    def __init__(self, ue, torres, controller, delta_t):
        self.ue = ue
        self.torres = torres
        self.controller = controller
        self.delta_t = delta_t
        self.tempo = 0.0

    def step(self):
        self.tempo += self.delta_t

        self.ue.mover(self.delta_t)

        report = self.ue.medir(self.torres, self.tempo)

        target, eventos_continuos, eventos_instantaneos = self.controller.processar_relatorio(report, self.delta_t)

        if target is not None and target != self.ue.ligado_a_celula:
            self.realizar_handover(target)
        
        distancias = {}
        rsrp_todas = {}
        rsrq_todas = {}

        for t in self.torres:
            dx = self.ue.posicao[0] - t.posicao[0]
            dy = self.ue.posicao[1] - t.posicao[1]
            dist = (dx**2 + dy**2) ** 0.5
            distancias[t.id_torre] = dist

            rsrp = t.calcular_sinal_recebido(self.ue.posicao)
            rsrq = rsrp - 3  # placeholder até modelo real
            rsrp_todas[t.id_torre] = rsrp
            rsrq_todas[t.id_torre] = rsrq

        
        serving_id = self.ue.ligado_a_celula
        serving_torre = next(t for t in self.torres if t.id_torre == serving_id)
        adjacentes = serving_torre.torres_adjacentes

        vizinhas_validas = {
            tid: rsrp for tid, rsrp in report.rsrp_vizinhas.items()
            if tid in adjacentes
        }

        if vizinhas_validas:
            melhor_vizinha_id = max(vizinhas_validas, key=vizinhas_validas.get)
            melhor_vizinha_rsrp = vizinhas_validas[melhor_vizinha_id]
        else:
            melhor_vizinha_id = -1
            melhor_vizinha_rsrp = -140.0

        print(self.controller.timers)
        return {
            "posicao_ue": self.ue.posicao,
            "celula_servidora": serving_id,
            "rsrp_serv": report.rsrp_serv,
            "melhor_vizinha": melhor_vizinha_id,
            "rsrp_vizinha": melhor_vizinha_rsrp,
            "handover": target is not None,
            "todas_torres": {
                tid: {
                    "dist": distancias[tid],
                    "rsrp": rsrp_todas[tid],
                    "rsrq": rsrq_todas[tid]
                }
                for tid in rsrp_todas
            },
            "eventos_continuos": eventos_continuos,
            "eventos_instantaneos": eventos_instantaneos,
            "ttt": self.controller.timers.get(report.ue_id, {}).copy()
        }


    def realizar_handover(self, nova_celula):
        for t in self.torres:
            t.desconectar_ue(self.ue.id_usuario)

        self.ue.conectar_a(nova_celula)

        for t in self.torres:
            if t.id_torre == nova_celula:
                t.conectar_ue(self.ue.id_usuario)
    
    def timetotrigger(self, evento):
        pass