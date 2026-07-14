import math
import random

from bounding_box import BoundingBox
from calculadora import Calculadora
from propagation_model import OkumuraHataModel
from torre import Torre


class MonteCarlo:
    def __init__(
        self,
        simulation_config,
        quantidade_duplas,
        rodada_atual=1,
        total_rodadas=1,
        seed=None,
        modelo_mobilidade="rwp_2d",
    ):
        if quantidade_duplas is None or int(quantidade_duplas) <= 0:
            raise ValueError("MonteCarlo requer uma quantidade positiva de duplas.")

        self.simulation_config = simulation_config
        self.quantidade_duplas = int(quantidade_duplas)
        self.rodada_atual = int(rodada_atual)
        self.total_rodadas = int(total_rodadas)
        self.modelo_mobilidade = modelo_mobilidade
        self.random = random.Random(seed if seed is not None else self.rodada_atual)

        self.torres = self._inicializar_componentes()
        self.bbox = BoundingBox(self.torres)
        self.calculadora = Calculadora(
            torres=self.torres,
            velocidade_ue=self.simulation_config.usuario_principal.velocidade,
            tempo_critico_ping_pong=self.simulation_config.runtime.tempo_critico_ping_pong_segundos,
            bbox=self.bbox,
            ttt_a3=self.simulation_config.runtime.ttt_padrao_segundos,
        )

        self._x_min_discreto = self._arredondar_inicio_discreto(self.bbox.x_min)
        self._x_max_discreto = self._arredondar_fim_discreto(self.bbox.x_max)
        self._y_min_discreto = self._arredondar_inicio_discreto(self.bbox.y_min)
        self._y_max_discreto = self._arredondar_fim_discreto(self.bbox.y_max)
        self._orcamento_ping_pong = (
            self.simulation_config.usuario_principal.velocidade
            * self.simulation_config.runtime.tempo_critico_ping_pong_segundos
        )
        self._orcamento_ping_pong_quadrado = self._orcamento_ping_pong ** 2
        if self._x_min_discreto > self._x_max_discreto or self._y_min_discreto > self._y_max_discreto:
            raise ValueError("A BoundingBox discreta do Monte Carlo nao possui pontos inteiros validos.")
        self._distancia_linear_min = self._arredondar_inicio_discreto(
            self.calculadora._distancia_reta_inicio()
        )
        self._distancia_linear_max = self._arredondar_fim_discreto(
            self.calculadora._distancia_reta_fim()
        )

    def _inicializar_componentes(self):
        torres = []
        runtime = self.simulation_config.runtime

        for tower_cfg in self.simulation_config.torres:
            prop_model = OkumuraHataModel(
                frequencia_mhz=900.0,
                potencia_tx_dbm=runtime.potencia_tx,
                altura_torre_m=50.0,
                altura_ue_m=1.5,
            )
            torres.append(
                Torre(
                    tower_config=tower_cfg,
                    propagation_model=prop_model,
                    limite_critico_global=runtime.limiar_critico_conexao,
                )
            )
        return torres

    def _arredondar_inicio_discreto(self, valor):
        return int(math.ceil(valor - 1e-9))

    def _arredondar_fim_discreto(self, valor):
        return int(math.floor(valor + 1e-9))

    def _sortear_ponto_na_area(self):
        return (
            self.random.randint(self._x_min_discreto, self._x_max_discreto),
            self.random.randint(self._y_min_discreto, self._y_max_discreto),
        )

    def _sortear_ponto_na_reta(self):
        distancia = self.random.randint(self._distancia_linear_min, self._distancia_linear_max)
        return self.calculadora._interpolar_na_reta(float(distancia))

    def _distancia_quadrada(self, ponto_a, ponto_b):
        dx = ponto_a[0] - ponto_b[0]
        dy = ponto_a[1] - ponto_b[1]
        return (dx * dx) + (dy * dy)

    def _normal_cdf(self, valor):
        return 0.5 * (1.0 + math.erf(valor / math.sqrt(2.0)))

    def _direcao_oposta(self, direcao):
        return "t1_para_t0" if direcao == "t0_para_t1" else "t0_para_t1"

    def _ids_origem_destino(self, direcao):
        if direcao == "t0_para_t1":
            return 0, 1
        return 1, 0

    def _delta_base(self, ponto, direcao):
        origem_id, destino_id = self._ids_origem_destino(direcao)
        if origem_id >= len(self.torres) or destino_id >= len(self.torres):
            return None

        torre_origem = self.torres[origem_id]
        torre_destino = self.torres[destino_id]
        rsrp_origem = torre_origem.calcular_sinal_recebido(ponto)
        rsrp_destino = torre_destino.calcular_sinal_recebido(ponto)
        return rsrp_destino - rsrp_origem

    def _ponto_apos_handover_deterministico_linear(self, ponto, direcao):
        distancia = self.calculadora._projetar_distancia_na_reta(ponto)
        handover_para_torre_0, handover_para_torre_1 = self.calculadora.intervalo_handover_retorno
        if direcao == "t0_para_t1":
            return distancia >= self._arredondar_inicio_discreto(handover_para_torre_1)
        return distancia <= self._arredondar_fim_discreto(handover_para_torre_0)

    def _ponto_apos_descricao_handover_2d(self, ponto, direcao):
        descricao = self.calculadora.descricoes_handover_2d[direcao]
        x, y = float(ponto[0]), float(ponto[1])
        if descricao["tipo"] == "linha":
            if descricao["lado_alvo"] == "direita":
                return x >= descricao["x"]
            return x <= descricao["x"]

        dist2 = ((x - descricao["centro_x"]) ** 2) + ((y - descricao["centro_y"]) ** 2)
        raio2 = descricao["raio"] ** 2
        if descricao["alvo_dentro"]:
            return dist2 <= raio2
        return dist2 >= raio2

    def _probabilidade_handover_deterministica(self, ponto, direcao):
        if self.modelo_mobilidade == "rwp_linear":
            return 1.0 if self._ponto_apos_handover_deterministico_linear(ponto, direcao) else 0.0
        return 1.0 if self._ponto_apos_descricao_handover_2d(ponto, direcao) else 0.0

    def _probabilidade_handover(self, ponto, direcao):
        fading = self.simulation_config.fading
        if not fading.habilitado or fading.sigma_db <= 0.0:
            return self._probabilidade_handover_deterministica(ponto, direcao)

        origem_id, _ = self._ids_origem_destino(direcao)
        if origem_id >= len(self.torres):
            return 0.0

        delta_base = self._delta_base(ponto, direcao)
        if delta_base is None:
            return 0.0

        torre_origem = self.torres[origem_id]
        margem_a3 = torre_origem.margem_A3
        sigma_diff = math.sqrt(2.0) * fading.sigma_db
        z = (margem_a3 - delta_base) / sigma_diff
        p_a3 = 1.0 - self._normal_cdf(z)

        ttt = self.simulation_config.runtime.ttt_padrao_segundos
        if ttt <= 0.0:
            return p_a3

        delta_t = self.simulation_config.execucao.delta_t_segundos
        tempo_independente = max(delta_t, fading.tempo_correlacao_s)
        expoente_ttt = max(1.0, ttt / tempo_independente)
        return p_a3 ** expoente_ttt

    def _handover_fading_confirmado(self, ponto, direcao):
        probabilidade = self._probabilidade_handover(ponto, direcao)
        return self.random.random() < probabilidade

    def _primeiro_handover_confirmado(self, ponto_anterior, direcao_primeiro):
        return self.calculadora.ponto_em_regiao_retorno(direcao_primeiro, ponto_anterior)

    def _classificar_ponto_p1_linear(self, ponto):
        lado = self.calculadora.classificar_area_p1(ponto)
        if lado == "direita":
            return "t0_para_t1"
        if lado == "esquerda":
            return "t1_para_t0"
        return None

    def _primeiro_handover_confirmado_linear(self, ponto_anterior, direcao_primeiro):
        distancia = self.calculadora._projetar_distancia_na_reta(ponto_anterior)
        handover_para_torre_0, handover_para_torre_1 = self.calculadora.intervalo_handover_retorno
        if direcao_primeiro == "t0_para_t1":
            return distancia <= self._arredondar_fim_discreto(handover_para_torre_1)
        return distancia >= self._arredondar_inicio_discreto(handover_para_torre_0)

    def _segundo_ponto_gera_ping_pong(self, ponto_primeiro, ponto_segundo, direcao_primeiro):
        return (
            self.calculadora.ponto_em_regiao_retorno(direcao_primeiro, ponto_segundo)
            and self._distancia_quadrada(ponto_primeiro, ponto_segundo) <= self._orcamento_ping_pong_quadrado
        )

    def _segundo_ponto_gera_ping_pong_linear(self, ponto_primeiro, ponto_segundo, direcao_primeiro):
        distancia_primeiro = self.calculadora._projetar_distancia_na_reta(ponto_primeiro)
        distancia_segundo = self.calculadora._projetar_distancia_na_reta(ponto_segundo)
        handover_para_torre_0, handover_para_torre_1 = self.calculadora.intervalo_handover_retorno

        if direcao_primeiro == "t0_para_t1":
            lado_correto = distancia_segundo <= self._arredondar_fim_discreto(handover_para_torre_0)
        else:
            lado_correto = distancia_segundo >= self._arredondar_inicio_discreto(handover_para_torre_1)

        return (
            lado_correto
            and abs(distancia_primeiro - distancia_segundo) <= self._orcamento_ping_pong
        )

    def _resultado_probabilistico(self, ping_pongs_esperados, handovers_esperados):
        return {
            "rodada": self.rodada_atual,
            "duplas_processadas": self.quantidade_duplas,
            "handovers_totais": int(round(handovers_esperados)),
            "handovers_esperados": handovers_esperados,
            "origens_sem_primeiro_handover": 0,
            "primeiros_handover_confirmados": int(round(handovers_esperados - ping_pongs_esperados)),
            "primeiros_handover_esperados": handovers_esperados - ping_pongs_esperados,
            "ping_pongs": int(round(ping_pongs_esperados)),
            "ping_pongs_esperados": ping_pongs_esperados,
            "probabilidade_ping_pong_empirica": ping_pongs_esperados / float(self.quantidade_duplas),
        }

    def _executar_linear_com_fading(self):
        ping_pongs_esperados = 0.0
        handovers_esperados = 0.0

        for _ in range(self.quantidade_duplas):
            ponto_inicial = self._sortear_ponto_na_reta()
            ponto_final = self._sortear_ponto_na_reta()
            direcao_primeiro = "t0_para_t1" if self.random.random() < 0.5 else "t1_para_t0"
            direcao_retorno = self._direcao_oposta(direcao_primeiro)

            p_ida = self._probabilidade_handover(ponto_inicial, direcao_primeiro)
            handovers_esperados += p_ida

            if abs(
                self.calculadora._projetar_distancia_na_reta(ponto_inicial)
                - self.calculadora._projetar_distancia_na_reta(ponto_final)
            ) <= self._orcamento_ping_pong:
                p_volta = self._probabilidade_handover(ponto_final, direcao_retorno)
                peso_ping_pong = p_ida * p_volta
                ping_pongs_esperados += peso_ping_pong
                handovers_esperados += peso_ping_pong

        return self._resultado_probabilistico(ping_pongs_esperados, handovers_esperados)

    def _executar_2d_com_fading(self):
        ping_pongs_esperados = 0.0
        handovers_esperados = 0.0

        for _ in range(self.quantidade_duplas):
            ponto_inicial = self._sortear_ponto_na_area()
            ponto_final = self._sortear_ponto_na_area()
            direcao_primeiro = "t0_para_t1" if self.random.random() < 0.5 else "t1_para_t0"
            direcao_retorno = self._direcao_oposta(direcao_primeiro)

            p_ida = self._probabilidade_handover(ponto_inicial, direcao_primeiro)
            handovers_esperados += p_ida

            if self._distancia_quadrada(ponto_inicial, ponto_final) <= self._orcamento_ping_pong_quadrado:
                p_volta = self._probabilidade_handover(ponto_final, direcao_retorno)
                peso_ping_pong = p_ida * p_volta
                ping_pongs_esperados += peso_ping_pong
                handovers_esperados += peso_ping_pong

        return self._resultado_probabilistico(ping_pongs_esperados, handovers_esperados)

    def _executar_linear(self):
        return self._executar_linear_com_fading()

    def executar(self):
        if self.modelo_mobilidade == "rwp_linear":
            return self._executar_linear()

        return self._executar_2d_com_fading()
