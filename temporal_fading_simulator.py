import math
import random

from fading_model import GaussianFadingModel
from propagation_model import OkumuraHataModel
from torre import Torre


class TemporalFadingSimulator:
    """Simulador temporal barato para estudar fading, A3, TTT e ping-pong.

    Ele evita o custo da simulacao completa com GUI/RWP, mas preserva o estado
    essencial: celula servidora atual, fading por link, TTT acumulado e historico
    de handovers para detectar ping-pong.
    """

    def __init__(self, simulation_config, *, modo_trajetoria="2d_config", seed=None, posicao_estatica=None):
        self.simulation_config = simulation_config
        self.modo_trajetoria = modo_trajetoria
        self.random = random.Random(seed)
        self.delta_t = simulation_config.execucao.delta_t_segundos
        self.duracao = simulation_config.execucao.duracao_total_segundos
        self.passos = max(0, int(math.ceil(self.duracao / self.delta_t)))
        self.posicao_estatica = posicao_estatica

        self.torres = self._inicializar_torres()
        self.torres_por_id = {torre.id_torre: torre for torre in self.torres}
        self.ids_torres = tuple(torre.id_torre for torre in self.torres)
        if len(self.torres) < 2:
            raise ValueError("O simulador temporal requer ao menos duas torres.")

        self.fading_model = GaussianFadingModel(
            habilitado=self.simulation_config.fading.habilitado,
            sigma_db=self.simulation_config.fading.sigma_db,
            tempo_correlacao_s=self.simulation_config.fading.tempo_correlacao_s,
            tempo_estabilidade_s=self.simulation_config.fading.tempo_estabilidade_s,
            delta_t_s=self.delta_t,
            seed=self.simulation_config.fading.seed if seed is None else seed,
        )
        self.rsrp_base_por_passo = self._precomputar_rsrp_base()

    def _inicializar_torres(self):
        runtime = self.simulation_config.runtime
        torres = []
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

    def _ponto_medio_torres(self):
        t0 = self.torres[0].posicao
        t1 = self.torres[1].posicao
        return ((t0[0] + t1[0]) / 2.0, (t0[1] + t1[1]) / 2.0)

    def _pontos_trajetoria_config(self):
        usuario = self.simulation_config.usuario_principal
        pontos = [usuario.posicao_inicial]
        pontos.extend(usuario.trajetoria)
        if len(pontos) < 2:
            pontos.append(self._ponto_medio_torres())
        return tuple(pontos)

    def _pontos_trajetoria_linear(self):
        return (self.torres[0].posicao, self.torres[1].posicao)

    def _interpolar_caminho_fechado(self, pontos, distancia_total):
        segmentos = []
        perimetro = 0.0
        for indice, ponto in enumerate(pontos):
            proximo = pontos[(indice + 1) % len(pontos)]
            comprimento = math.dist(ponto, proximo)
            if comprimento <= 0.0:
                continue
            segmentos.append((ponto, proximo, comprimento))
            perimetro += comprimento

        if perimetro <= 0.0:
            return pontos[0]

        distancia = distancia_total % perimetro
        acumulado = 0.0
        for inicio, fim, comprimento in segmentos:
            if acumulado + comprimento >= distancia:
                frac = (distancia - acumulado) / comprimento
                return (
                    inicio[0] + ((fim[0] - inicio[0]) * frac),
                    inicio[1] + ((fim[1] - inicio[1]) * frac),
                )
            acumulado += comprimento
        return segmentos[-1][1]

    def _posicao_no_tempo(self, tempo):
        if self.modo_trajetoria == "estatico":
            return self.posicao_estatica or self._ponto_medio_torres()
        if self.modo_trajetoria == "linear":
            pontos = self._pontos_trajetoria_linear()
        elif self.modo_trajetoria == "2d_config":
            pontos = self._pontos_trajetoria_config()
        else:
            raise ValueError(f"Modo temporal desconhecido: {self.modo_trajetoria}")

        distancia_total = self.simulation_config.usuario_principal.velocidade * tempo
        return self._interpolar_caminho_fechado(pontos, distancia_total)

    def _precomputar_rsrp_base(self):
        valores = []
        for passo in range(1, self.passos + 1):
            tempo = passo * self.delta_t
            posicao = self._posicao_no_tempo(tempo)
            valores.append(
                tuple(torre.calcular_sinal_recebido(posicao) for torre in self.torres)
            )
        return tuple(valores)

    def _rsrp_medido_por_passo(self, indice_passo):
        medidas = {}
        rsrp_base_passo = self.rsrp_base_por_passo[indice_passo]
        for indice, torre in enumerate(self.torres):
            medidas[torre.id_torre] = self.fading_model.aplicar(
                rsrp_base_passo[indice],
                link_id=(1, torre.id_torre),
            )
        return medidas

    def executar(self):
        servidor = self.simulation_config.usuario_principal.ligado_a_celula_inicial
        if servidor is None:
            servidor = self.torres[0].id_torre

        ttt_alvo = None
        ttt_acumulado = 0.0
        handovers = 0
        ping_pongs = 0
        falhas_ttt = 0
        ultima_celula = None
        tempo_ultimo_handover = -math.inf
        tempo_critico = self.simulation_config.runtime.tempo_critico_ping_pong_segundos
        margem_por_torre = {
            torre.id_torre: torre.margem_A3
            for torre in self.torres
        }

        for passo in range(1, self.passos + 1):
            tempo = passo * self.delta_t
            medidas = self._rsrp_medido_por_passo(passo - 1)

            serv_rsrp = medidas[servidor]
            vizinhas = {
                tid: rsrp
                for tid, rsrp in medidas.items()
                if tid != servidor
            }
            if not vizinhas:
                continue

            alvo, alvo_rsrp = max(vizinhas.items(), key=lambda item: item[1])
            margem = margem_por_torre[servidor]
            cond_a3 = alvo_rsrp > serv_rsrp + margem

            if cond_a3:
                if ttt_alvo == alvo:
                    ttt_acumulado += self.delta_t
                else:
                    ttt_alvo = alvo
                    ttt_acumulado = self.delta_t
            else:
                if ttt_acumulado > 0.0:
                    falhas_ttt += 1
                ttt_alvo = None
                ttt_acumulado = 0.0

            if ttt_alvo is None:
                continue

            ttt_necessario = self.simulation_config.runtime.ttt_padrao_segundos
            if ttt_acumulado < ttt_necessario:
                continue

            novo_servidor = ttt_alvo
            if ultima_celula == novo_servidor and (tempo - tempo_ultimo_handover) <= tempo_critico:
                ping_pongs += 1

            ultima_celula = servidor
            servidor = novo_servidor
            tempo_ultimo_handover = tempo
            handovers += 1
            ttt_alvo = None
            ttt_acumulado = 0.0

        return {
            "modo_trajetoria": self.modo_trajetoria,
            "duracao_s": self.duracao,
            "delta_t_s": self.delta_t,
            "handovers": handovers,
            "ping_pongs": ping_pongs,
            "falhas_ttt": falhas_ttt,
            "taxa_handovers_s": handovers / self.duracao if self.duracao > 0.0 else 0.0,
            "taxa_ping_pongs_s": ping_pongs / self.duracao if self.duracao > 0.0 else 0.0,
            "celula_final": servidor,
        }
