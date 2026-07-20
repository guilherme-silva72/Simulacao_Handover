class Torre:
    def __init__(
        self,
        *,
        tower_config,
        propagation_model,
        limite_critico_global,
    ):
        self.id_torre = tower_config.id_torre
        self.posicao = tower_config.posicao
        self.potencia_tx = propagation_model.potencia_tx_dbm
        self.propagation_model = propagation_model
        self.torres_adjacentes = tower_config.torres_adjacentes
        self.ues_conectados = set()
        self.limite_user = tower_config.limite_user
        self.limite_critico = limite_critico_global

        # ---------------- LIMIARES DE HANDOVER ----------------
        self.limiar_A1 = tower_config.limiares_ho.a1
        self.limiar_A2 = tower_config.limiares_ho.a2
        self.margem_A3 = tower_config.limiares_ho.a3_margem
        self.limiar_A4 = tower_config.limiares_ho.a4
        self.limiar_A5_1 = tower_config.limiares_ho.a5_1
        self.limiar_A5_2 = tower_config.limiares_ho.a5_2
        self._cache_rsrp_por_posicao = {}

    # ----------------------------------------------------------

    def calcular_sinal_recebido(self, posicao_ue):
        chave = (float(posicao_ue[0]), float(posicao_ue[1]))
        if chave in self._cache_rsrp_por_posicao:
            return self._cache_rsrp_por_posicao[chave]
        distancia = self.distancia(posicao_ue)
        rsrp = self.propagation_model.calcular_rsrp(distancia)
        self._cache_rsrp_por_posicao[chave] = rsrp
        return rsrp

    def distancia(self, pos):
        return ((pos[0] - self.posicao[0]) ** 2 + (pos[1] - self.posicao[1]) ** 2) ** 0.5

    def conectar_ue(self, ue_id):
        self.ues_conectados.add(ue_id)

    def desconectar_ue(self, ue_id):
        self.ues_conectados.discard(ue_id)
    
    def obter_raio_por_rsrp(self, limiar_rsrp_dbm):
        """Retorna a distância exata baseada no modelo de propagação."""
        return self.propagation_model.calcular_distancia_por_rsrp(limiar_rsrp_dbm)

    def obter_raio_alcance(self):
        """Borda externa baseada no limiar de conexão mínima (A5_2)."""
        return self.obter_raio_por_rsrp(self.limiar_A5_2)

    def obter_raio_A1(self):
        """Raio no qual a servidora ainda está confortavelmente acima de A1."""
        return self.obter_raio_por_rsrp(self.limiar_A1)

    def obter_raio_A2(self):
        """Raio a partir do qual o UE passa a procurar sinal melhor."""
        return self.obter_raio_por_rsrp(self.limiar_A2)

    def obter_raio_A4(self):
        """Raio correspondente ao limiar A4 da servidora."""
        return self.obter_raio_por_rsrp(self.limiar_A4)

    def obter_raio_histerese(self):
        """
        Mantido por compatibilidade.
        A histerese A3 não é um limiar puramente radial da servidora: ela depende
        da comparação com o sinal das vizinhas. Por isso, usamos A2 apenas como
        referência visual local.
        """
        return self.obter_raio_A2()

    def obter_raio_limite_critico(self):
        """Usa o valor unificado do config."""
        return self.obter_raio_por_rsrp(self.limite_critico)
