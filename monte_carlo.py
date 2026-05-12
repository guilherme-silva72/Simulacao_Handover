import math
import random

from bounding_box import BoundingBox
from calculadora import Calculadora
from propagation_model import OkumuraHataModel
from torre import Torre


class MonteCarlo:
    def __init__(self, simulation_config, quantidade_duplas, rodada_atual=1, total_rodadas=1, seed=None):
        if quantidade_duplas is None or int(quantidade_duplas) <= 0:
            raise ValueError("MonteCarlo requer uma quantidade positiva de duplas.")

        self.simulation_config = simulation_config
        self.quantidade_duplas = int(quantidade_duplas)
        self.rodada_atual = int(rodada_atual)
        self.total_rodadas = int(total_rodadas)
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
        self._x_handover_para_torre_0 = self.calculadora.ponto_handover_para_torre_0[0]
        self._x_handover_para_torre_1 = self.calculadora.ponto_handover_para_torre_1[0]
        self._gap_handover = self._x_handover_para_torre_1 - self._x_handover_para_torre_0
        self._orcamento_ping_pong = (
            self.simulation_config.usuario_principal.velocidade
            * self.simulation_config.runtime.tempo_critico_ping_pong_segundos
        )
        self._orcamento_ping_pong_quadrado = self._orcamento_ping_pong ** 2
        self._orcamento_util_primeiro_ponto = max(0.0, self._orcamento_ping_pong - self._gap_handover)
        if self._x_min_discreto > self._x_max_discreto or self._y_min_discreto > self._y_max_discreto:
            raise ValueError("A BoundingBox discreta do Monte Carlo nao possui pontos inteiros validos.")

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

    def _primeiro_ponto_util(self, ponto):
        x_primeiro = ponto[0]
        if x_primeiro < self._x_handover_para_torre_0:
            delta = self._x_handover_para_torre_0 - x_primeiro
            return delta < self._orcamento_util_primeiro_ponto, delta, "esquerda"
        if x_primeiro > self._x_handover_para_torre_1:
            delta = x_primeiro - self._x_handover_para_torre_1
            return delta < self._orcamento_util_primeiro_ponto, delta, "direita"
        return False, 0.0, "centro"

    def _segundo_ponto_gera_ping_pong(self, ponto_primeiro, ponto_segundo, direcao_primeiro):
        if direcao_primeiro == "direita":
            return (
                ponto_segundo[0] < self._x_handover_para_torre_0
                and self._distancia_quadrada(ponto_primeiro, ponto_segundo) <= self._orcamento_ping_pong_quadrado
            )
        if direcao_primeiro == "esquerda":
            return (
                ponto_segundo[0] > self._x_handover_para_torre_1
                and self._distancia_quadrada(ponto_primeiro, ponto_segundo) <= self._orcamento_ping_pong_quadrado
            )
        return False

    def _primeiro_handover_confirmado(self, ponto_anterior, ponto_primeiro, direcao_primeiro):
        if direcao_primeiro == "direita":
            return ponto_anterior[0] < self._x_handover_para_torre_1 and ponto_primeiro[0] > self._x_handover_para_torre_1
        if direcao_primeiro == "esquerda":
            return ponto_anterior[0] > self._x_handover_para_torre_0 and ponto_primeiro[0] < self._x_handover_para_torre_0
        return False

    def _distancia_quadrada(self, ponto_a, ponto_b):
        dx = ponto_a[0] - ponto_b[0]
        dy = ponto_a[1] - ponto_b[1]
        return (dx * dx) + (dy * dy)

    def executar(self):
        ping_pongs = 0
        origens_sem_primeiro_handover = 0
        primeiros_handover_confirmados = 0
        origem_atual = self.torres[0].posicao

        for _ in range(self.quantidade_duplas):
            ponto_inicial = self._sortear_ponto_na_area()
            ponto_final = self._sortear_ponto_na_area()

            ponto_inicial_util, _delta, direcao_primeiro = self._primeiro_ponto_util(
                ponto_inicial
            )
            if (
                not ponto_inicial_util
                or not self._primeiro_handover_confirmado(
                    origem_atual,
                    ponto_inicial,
                    direcao_primeiro,
                )
            ):
                origens_sem_primeiro_handover += 1
            else:
                primeiros_handover_confirmados += 1
                if self._segundo_ponto_gera_ping_pong(
                    ponto_inicial,
                    ponto_final,
                    direcao_primeiro,
                ):
                    ping_pongs += 1

            origem_atual = ponto_final

        handovers_totais = primeiros_handover_confirmados + ping_pongs
        return {
            "rodada": self.rodada_atual,
            "duplas_processadas": self.quantidade_duplas,
            "handovers_totais": handovers_totais,
            "origens_sem_primeiro_handover": origens_sem_primeiro_handover,
            "primeiros_handover_confirmados": primeiros_handover_confirmados,
            "ping_pongs": ping_pongs,
            "probabilidade_ping_pong_empirica": ping_pongs / float(self.quantidade_duplas),
        }
