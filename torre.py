class Torre:
    def __init__(
        self,
        *,
        id_torre,
        posicao,
        potencia_tx,
        propagation_model,
        torres_adjacentes,
        limiares_ho,
        limite_user
    ):
        self.id_torre = id_torre
        self.posicao = posicao
        self.potencia_tx = potencia_tx
        self.propagation_model = propagation_model
        self.torres_adjacentes = torres_adjacentes
        self.ues_conectados = set()
        self.limite_user = limite_user

        # ---------------- LIMIARES DE HANDOVER ----------------
        self.limiar_A1 = limiares_ho["A1"]
        self.limiar_A2 = limiares_ho["A2"]
        self.margem_A3 = limiares_ho["A3_margem"]
        self.limiar_A4 = limiares_ho["A4"]
        self.limiar_A5_1 = limiares_ho["A5_1"]
        self.limiar_A5_2 = limiares_ho["A5_2"]

    # ----------------------------------------------------------

    def calcular_sinal_recebido(self, posicao_ue):
        distancia = self.distancia(posicao_ue)
        return self.propagation_model.calcular_rsrp(distancia)

    def distancia(self, pos):
        return ((pos[0] - self.posicao[0]) ** 2 + (pos[1] - self.posicao[1]) ** 2) ** 0.5

    def conectar_ue(self, ue_id):
        self.ues_conectados.add(ue_id)

    def desconectar_ue(self, ue_id):
        self.ues_conectados.discard(ue_id)