import math


class Calculadora:
    def __init__(self, torres, velocidade_ue, tempo_critico_ping_pong, bbox, ttt_a3=0.0):
        if len(torres) < 2:
            raise ValueError("A calculadora requer ao menos duas torres.")

        self.torres = torres
        self.velocidade_ue = float(velocidade_ue)
        self.tempo_critico_ping_pong = float(tempo_critico_ping_pong)
        self.ttt_a3 = float(ttt_a3)
        self.bbox = bbox
        self.margem_a3 = min(float(torre.margem_A3) for torre in torres[:2])
        self.segmento_reta_rwp_linear = self._calcular_segmento_reta_rwp_linear()
        self.intervalo_handover_retorno = self._calcular_intervalo_handover_retorno()
        self.distancia_handover_para_torre_0 = self.intervalo_handover_retorno[0]
        self.distancia_handover_para_torre_1 = self.intervalo_handover_retorno[1]
        self.ponto_handover_para_torre_0 = self._interpolar_na_reta(
            self.distancia_handover_para_torre_0
        )
        self.ponto_handover_para_torre_1 = self._interpolar_na_reta(
            self.distancia_handover_para_torre_1
        )
        self.segmento = self._calcular_segmento_ping_pong()
        self.segmento_ping_pong = self.segmento
        self.segmentos_destino_ping_pong = self._calcular_segmentos_destino_ping_pong()
        self.probabilidade_ping_pong_por_destino = self._calcular_probabilidade_ping_pong_por_destino()
        self.segmentos_fora_histerese = self._calcular_segmentos_fora_histerese()
        self.probabilidade_troca_entre_segmentos_fora_histerese = (
            self._calcular_probabilidade_troca_entre_segmentos()
        )

    def _calcular_segmento_ping_pong(self):
        distancia_inicio = self._distancia_reta_inicio()
        distancia_fim = self._distancia_reta_fim()
        handover_para_torre_0, handover_para_torre_1 = self.intervalo_handover_retorno
        distancia_entre_handovers = handover_para_torre_1 - handover_para_torre_0
        folga_ping_pong = max(
            0.0,
            (self.velocidade_ue * self.tempo_critico_ping_pong) - distancia_entre_handovers,
        )

        inicio = max(distancia_inicio, handover_para_torre_0 - folga_ping_pong)
        fim = min(distancia_fim, handover_para_torre_1 + folga_ping_pong)
        return (
            self._interpolar_na_reta(inicio),
            self._interpolar_na_reta(fim),
        )

    def _calcular_segmento_reta_rwp_linear(self):
        origem = self.torres[0].posicao
        destino = self.torres[1].posicao

        vetor_x = float(destino[0] - origem[0])
        vetor_y = float(destino[1] - origem[1])
        if abs(vetor_x) < 1e-12 and abs(vetor_y) < 1e-12:
            raise ValueError("As torres que definem a reta nao podem ocupar a mesma posicao.")

        limites = []
        for componente_origem, componente_vetor, minimo, maximo in (
            (float(origem[0]), vetor_x, self.bbox.x_min, self.bbox.x_max),
            (float(origem[1]), vetor_y, self.bbox.y_min, self.bbox.y_max),
        ):
            if abs(componente_vetor) < 1e-12:
                if componente_origem < minimo or componente_origem > maximo:
                    raise ValueError("A reta do RWP linear nao cruza a BoundingBox.")
                limites.append((-math.inf, math.inf))
            else:
                t0 = (minimo - componente_origem) / componente_vetor
                t1 = (maximo - componente_origem) / componente_vetor
                limites.append((min(t0, t1), max(t0, t1)))

        t_min = max(limite[0] for limite in limites)
        t_max = min(limite[1] for limite in limites)
        if t_min > t_max:
            raise ValueError("Nao existe trecho valido da reta do RWP linear dentro da BoundingBox.")

        ponto_inicial = (
            float(origem[0]) + (vetor_x * t_min),
            float(origem[1]) + (vetor_y * t_min),
        )
        ponto_final = (
            float(origem[0]) + (vetor_x * t_max),
            float(origem[1]) + (vetor_y * t_max),
        )
        return (ponto_inicial, ponto_final)

    def _calcular_faixa_histerese_na_reta(self):
        origem = self.torres[0].posicao
        destino = self.torres[1].posicao
        distancia_torres = math.dist(origem, destino)
        if distancia_torres == 0:
            raise ValueError("As torres que definem a reta nao podem ocupar a mesma posicao.")

        modelo = self.torres[0].propagation_model
        coef_b = 44.9 - 6.55 * math.log10(modelo.hb)
        razao = 10 ** (self.margem_a3 / coef_b)

        if abs(razao - 1.0) < 1e-12:
            posicao_1 = distancia_torres / 2.0
            posicao_2 = distancia_torres / 2.0
        else:
            posicao_1 = distancia_torres / (1.0 + razao)
            posicao_2 = (razao * distancia_torres) / (1.0 + razao)

        return min(posicao_1, posicao_2), max(posicao_1, posicao_2)

    def _interpolar_na_reta(self, distancia_a_partir_da_origem):
        origem = self.torres[0].posicao
        destino = self.torres[1].posicao
        distancia_torres = math.dist(origem, destino)
        fator = distancia_a_partir_da_origem / distancia_torres
        return (
            float(origem[0]) + ((float(destino[0]) - float(origem[0])) * fator),
            float(origem[1]) + ((float(destino[1]) - float(origem[1])) * fator),
        )

    def _calcular_segmentos_fora_histerese(self):
        origem = self.torres[0].posicao
        segmento_inicio, segmento_fim = self.segmento
        distancia_inicio = math.dist(origem, segmento_inicio)
        distancia_fim = math.dist(origem, segmento_fim)
        limite_histerese_inicio, limite_histerese_fim = self._calcular_faixa_histerese_na_reta()

        intervalos_validos = []
        if distancia_inicio < limite_histerese_inicio:
            intervalo_fim = min(distancia_fim, limite_histerese_inicio)
            if intervalo_fim > distancia_inicio:
                intervalos_validos.append((distancia_inicio, intervalo_fim))

        if distancia_fim > limite_histerese_fim:
            intervalo_inicio = max(distancia_inicio, limite_histerese_fim)
            if distancia_fim > intervalo_inicio:
                intervalos_validos.append((intervalo_inicio, distancia_fim))

        return tuple(
            (
                self._interpolar_na_reta(inicio),
                self._interpolar_na_reta(fim),
            )
            for inicio, fim in intervalos_validos
        )

    def _distancia_reta_inicio(self):
        origem = self.torres[0].posicao
        return self._projetar_distancia_na_reta(self.segmento_reta_rwp_linear[0], origem)

    def _distancia_reta_fim(self):
        origem = self.torres[0].posicao
        return self._projetar_distancia_na_reta(self.segmento_reta_rwp_linear[1], origem)

    def _projetar_distancia_na_reta(self, ponto, origem=None):
        if origem is None:
            origem = self.torres[0].posicao
        destino = self.torres[1].posicao
        vetor_x = float(destino[0] - origem[0])
        vetor_y = float(destino[1] - origem[1])
        norma = math.hypot(vetor_x, vetor_y)
        if norma == 0:
            raise ValueError("As torres que definem a reta nao podem ocupar a mesma posicao.")

        return (
            ((float(ponto[0]) - float(origem[0])) * vetor_x)
            + ((float(ponto[1]) - float(origem[1])) * vetor_y)
        ) / norma

    def _calcular_intervalo_handover_retorno(self):
        limite_histerese_inicio, limite_histerese_fim = self._calcular_faixa_histerese_na_reta()
        atraso_ttt_distancia = self.velocidade_ue * self.ttt_a3

        handover_para_torre_1 = limite_histerese_fim + atraso_ttt_distancia
        handover_para_torre_0 = limite_histerese_inicio - atraso_ttt_distancia
        return handover_para_torre_0, handover_para_torre_1

    def _calcular_segmentos_destino_ping_pong(self):
        handover_para_torre_0, handover_para_torre_1 = self.intervalo_handover_retorno
        distancia_entre_handovers_reversos = handover_para_torre_1 - handover_para_torre_0
        orcamento_retorno = (self.velocidade_ue * self.tempo_critico_ping_pong) - distancia_entre_handovers_reversos

        if orcamento_retorno <= 0:
            return tuple()

        distancia_inicio = self._distancia_reta_inicio()
        distancia_fim = self._distancia_reta_fim()
        folga_por_lado = orcamento_retorno

        intervalo_esquerda = (
            max(distancia_inicio, handover_para_torre_0 - folga_por_lado),
            min(distancia_fim, handover_para_torre_0),
        )
        intervalo_direita = (
            max(distancia_inicio, handover_para_torre_1),
            min(distancia_fim, handover_para_torre_1 + folga_por_lado),
        )

        intervalos_validos = []
        for inicio, fim in (intervalo_esquerda, intervalo_direita):
            if fim > inicio:
                intervalos_validos.append((inicio, fim))

        return tuple(
            (
                self._interpolar_na_reta(inicio),
                self._interpolar_na_reta(fim),
            )
            for inicio, fim in intervalos_validos
        )

    def _calcular_probabilidade_ping_pong_por_destino(self):
        distancia_inicio = self._distancia_reta_inicio()
        distancia_fim = self._distancia_reta_fim()
        comprimento_total = distancia_fim - distancia_inicio
        if comprimento_total <= 0:
            return 0.0

        handover_para_torre_0, handover_para_torre_1 = self.intervalo_handover_retorno
        distancia_entre_handovers_reversos = handover_para_torre_1 - handover_para_torre_0
        orcamento_retorno = (self.velocidade_ue * self.tempo_critico_ping_pong) - distancia_entre_handovers_reversos
        if orcamento_retorno <= 0:
            return 0.0

        comprimento_origem_para_direita = max(0.0, handover_para_torre_1 - distancia_inicio)
        comprimento_origem_para_esquerda = max(0.0, distancia_fim - handover_para_torre_0)
        comprimento_primeiro_ponto_util = max(0.0, orcamento_retorno)
        comprimento_medio_segundo_ponto = comprimento_primeiro_ponto_util / 2.0

        prob_ping_pong_apos_handover_direita = (
            (comprimento_primeiro_ponto_util / comprimento_total)
            * (comprimento_origem_para_direita / comprimento_total)
            * (comprimento_medio_segundo_ponto / comprimento_total)
        )
        prob_ping_pong_apos_handover_esquerda = (
            (comprimento_primeiro_ponto_util / comprimento_total)
            * (comprimento_origem_para_esquerda / comprimento_total)
            * (comprimento_medio_segundo_ponto / comprimento_total)
        )
        return prob_ping_pong_apos_handover_direita + prob_ping_pong_apos_handover_esquerda

    def estimar_ping_pongs_por_destinos(self, quantidade_destinos):
        return float(quantidade_destinos) * self.probabilidade_ping_pong_por_destino

    def estimar_ping_pongs_por_duplas(self, quantidade_duplas):
        return self.estimar_ping_pongs_por_destinos(float(quantidade_duplas) * 2.0)

    def _calcular_probabilidade_troca_entre_segmentos(self):
        if len(self.segmentos_fora_histerese) < 2:
            return 0.0

        comprimento_total = math.dist(
            self.segmento_reta_rwp_linear[0],
            self.segmento_reta_rwp_linear[1],
        )
        if comprimento_total <= 0:
            return 0.0

        comprimento_1 = math.dist(
            self.segmentos_fora_histerese[0][0],
            self.segmentos_fora_histerese[0][1],
        )
        comprimento_2 = math.dist(
            self.segmentos_fora_histerese[1][0],
            self.segmentos_fora_histerese[1][1],
        )

        prob_1_depois_2 = (comprimento_1 / comprimento_total) * (comprimento_2 / comprimento_total)
        prob_2_depois_1 = (comprimento_2 / comprimento_total) * (comprimento_1 / comprimento_total)
        return prob_1_depois_2 + prob_2_depois_1
