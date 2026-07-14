import numpy as np
import math
import random 

class MobilityModel:
    """
    Superclasse genérica (interface) para modelos de mobilidade.
    Define a estrutura básica e os métodos que todos os modelos devem implementar.

    Ajustes:
      - Atributos internos encapsulados (_posicao, _velocidade, _direcao)
      - Propriedades posicao, velocidade e direcao para acesso controlado
        sem alterar a lógica existente das subclasses.
    """
    def __init__(self, posicao_inicial: tuple, velocidade: float):
        # A posição é armazenada como array de float para cálculos precisos.
        self._posicao = self.quantizar_ponto(posicao_inicial)
        self._velocidade = float(velocidade)  # Unidades por delta_t (e.g., metros/segundo)
        # Direção normalizada (vetor unitário)
        self._direcao = np.array([0.0, 0.0])  
        self.contador_novos_destinos = 0

    # --- Propriedades para acesso controlado ---
    @property
    def posicao(self) -> np.ndarray:
        return self._posicao

    @posicao.setter
    def posicao(self, p: tuple):
        self._posicao = self.quantizar_ponto(p)

    @property
    def velocidade(self) -> float:
        return self._velocidade

    @velocidade.setter
    def velocidade(self, v: float):
        self._velocidade = float(v)

    @property
    def direcao(self) -> np.ndarray:
        return self._direcao

    @direcao.setter
    def direcao(self, d):
        arr = np.array(d, dtype=float)
        # evita divisão por zero em normalizações posteriores
        self._direcao = arr

    def definir_direcao(self, destino: tuple):
        """
        Calcula e define a direção do movimento baseada em um ponto de destino.
        Pode ser ignorado ou adaptado por modelos puramente aleatórios.
        """
        vetor_destino = np.array(destino) - self.posicao
        distancia = np.linalg.norm(vetor_destino)
        if distancia > 0:
            self.direcao = vetor_destino / distancia
        else:
            self.direcao = np.array([0.0, 0.0])

    @staticmethod
    def quantizar_ponto(ponto):
        x, y = ponto
        return np.array([float(round(x)), float(round(y))], dtype=float)

    def definir_posicao_continua(self, ponto):
        self._posicao = np.array(ponto, dtype=float)

    def atualizar_posicao(self, delta_t: float) -> tuple:
        """
        Calcula o deslocamento, aplica-o à posição atual e retorna a nova posição.
        DEVE ser implementado pelas subclasses.
        """
        raise NotImplementedError("O método 'atualizar_posicao' deve ser implementado pela subclasse.")

    def registrar_novo_destino(self):
        """Conta quantas vezes o modelo atribuiu um novo destino ao UE."""
        self.contador_novos_destinos += 1

# ----------------------------------------------------------------------

class DriftModel(MobilityModel):
    """
    Modelo de Mobilidade com Trajetória Determinística (para o destino)
    e um componente Aleatório (Drift/Ruído) adicionado.
    """
    def __init__(self, posicao_inicial: tuple, velocidade: float, desvio_max: float):
        super().__init__(posicao_inicial, velocidade)
        self._desvio_max = float(desvio_max) # Ruído máximo (em unidades de distância)

    @property
    def desvio_max(self) -> float:
        return self._desvio_max

    @desvio_max.setter
    def desvio_max(self, v: float):
        self._desvio_max = float(v)

    def atualizar_posicao(self, delta_t: float) -> tuple:
        """
        Atualiza a posição combinando o movimento direcional (passo_max) com o ruído (drift).
        Assume que self.direcao foi definida pelo UE antes desta chamada.
        """
        # 1. Movimento Determinístico (em direção ao destino)
        passo_max = self.velocidade * delta_t
        vetor_drift = self.direcao * passo_max

        # 2. Movimento Aleatório (Ruído/Drift)
        # Cria um vetor de ruído em uma direção aleatória dentro do limite desvio_max
        angulo_aleatorio = 2 * np.pi * np.random.rand()
        ruido_magnitude = self.desvio_max * np.random.rand() # Magnitude do ruído
        ruido_x = ruido_magnitude * np.cos(angulo_aleatorio)
        ruido_y = ruido_magnitude * np.sin(angulo_aleatorio)
        vetor_ruido = np.array([ruido_x, ruido_y])

        # 3. Nova Posição
        nova_pos_float = self.posicao + vetor_drift + vetor_ruido
        self.definir_posicao_continua(nova_pos_float)
        
        return tuple(self.posicao)

# ----------------------------------------------------------------------

class RandomWalkModel(MobilityModel):
    """
    Random Walk com Persistência: O UE caminha em uma direção por um intervalo
    de tempo antes de mudar, garantindo que ele explore o mapa de 10k x 10k.
    Inclui detecção de bordas para evitar que saia da tela.
    """
    def __init__(self, posicao_inicial: tuple, velocidade: float, limite_mapa: float = 10000.0):
        super().__init__(posicao_inicial, velocidade)
        self.limite_mapa = limite_mapa
        self.tempo_na_direcao = 0.0
        self.intervalo_mudanca = random.uniform(500, 1000) # Muda de direção a cada 50-100s
        self._escolher_nova_direcao_aleatoria()

    def _escolher_nova_direcao_aleatoria(self):
        """Define um novo vetor unitário de direção aleatória."""
        angulo = 2 * np.pi * np.random.rand()
        self.direcao = np.array([np.cos(angulo), np.sin(angulo)])
        self.tempo_na_direcao = 0.0
        # Define quanto tempo ele manterá essa nova direção
        self.intervalo_mudanca = random.uniform(500,1000)

    def atualizar_posicao(self, delta_t: float) -> tuple:
        self.tempo_na_direcao += delta_t

        # 1. Verifica se é hora de mudar de direção por tempo
        if self.tempo_na_direcao >= self.intervalo_mudanca:
            self._escolher_nova_direcao_aleatoria()

        # 2. Cálculo do deslocamento pretendido
        proxima_pos = self.posicao + (self.direcao * self.velocidade * delta_t)

        # 3. Tratamento de Fronteiras (Bounce/Rebatimento)
        # Se bater em X ou Y, inverte a componente do vetor e força nova direção
        saiu_da_borda = False
        if proxima_pos[0] <= 0 or proxima_pos[0] >= self.limite_mapa:
            self.direcao[0] *= -1 # Inverte direção X
            saiu_da_borda = True
            
        if proxima_pos[1] <= 0 or proxima_pos[1] >= self.limite_mapa:
            self.direcao[1] *= -1 # Inverte direção Y
            saiu_da_borda = True

        if saiu_da_borda:
            # Recalcula a posição após rebater para garantir que está dentro
            self.definir_posicao_continua(self.posicao + (self.direcao * self.velocidade * delta_t))
        else:
            self.definir_posicao_continua(proxima_pos)

        return tuple(self.posicao)
    

class StaticModel(MobilityModel):
    """Modelo em que o UE permanece fixo durante toda a simulacao."""

    def __init__(self, posicao_inicial: tuple, velocidade: float, bbox=None):
        super().__init__(posicao_inicial, velocidade)
        self.bbox = bbox

    def coordenada_valida(self, x: float, y: float) -> bool:
        if self.bbox is None:
            return True
        return self.bbox.contem(x, y)

    def atualizar_posicao(self, delta_t: float) -> tuple:
        return tuple(self.posicao)


class StraightLineModel(MobilityModel):
    """
    Mobilidade determinística por Waypoints com efeito 'Bate-Volta':
    Ao chegar no último ponto, percorre o caminho inverso até o primeiro.
    """
    def __init__(self, posicao_inicial: tuple, velocidade: float, waypoints: tuple):
        super().__init__(posicao_inicial, velocidade)
        self.lista_waypoints = list(waypoints)
        self.indice_atual = 0
        self.sentido_direto = True # True = indo para o fim, False = voltando
        # Removida a chamada recursiva do init

    def _avancar_indice(self):
        """Gerencia a lógica de inversão de sentido nas extremidades da lista."""
        if self.sentido_direto:
            if self.indice_atual < len(self.lista_waypoints) - 1:
                self.indice_atual += 1
            else:
                # Chegou no último: inverte o sentido e começa a voltar
                self.sentido_direto = False
                self.indice_atual -= 1
        else:
            if self.indice_atual > 0:
                self.indice_atual -= 1
            else:
                # Chegou no primeiro: inverte o sentido e começa a ir direto
                self.sentido_direto = True
                self.indice_atual += 1

    def atualizar_posicao(self, delta_t: float) -> tuple:
        # Se não houver waypoints, permanece estático
        if not self.lista_waypoints:
            return tuple(self.posicao)

        # Distância total que o UE pode percorrer neste frame (0.16s)
        distancia_restante_no_frame = self.velocidade * delta_t 

        # Loop para processar o movimento (permite atingir o ponto e já começar a ir para o próximo no mesmo frame)
        # Limite de iterações para segurança, embora a lógica impeça recursão infinita
        for _ in range(len(self.lista_waypoints)):
            if distancia_restante_no_frame <= 0:
                break

            proximo_ponto = np.array(self.lista_waypoints[self.indice_atual], dtype=float)
            vetor_direcao = proximo_ponto - self.posicao
            distancia_ate_destino = np.linalg.norm(vetor_direcao)

            # Caso 1: O UE chega no waypoint atual dentro deste frame
            if distancia_restante_no_frame >= distancia_ate_destino and distancia_ate_destino > 0:
                self.posicao = proximo_ponto
                distancia_restante_no_frame -= distancia_ate_destino
                self._avancar_indice() # Inverte o sentido se necessário
                # O loop continua para usar o resto do tempo indo ao próximo ponto
            
            # Caso 2: O UE já está exatamente sobre o waypoint (ajuste de precisão)
            elif distancia_ate_destino <= 1e-6:
                self._avancar_indice()
            
            # Caso 3: O UE se move em direção ao waypoint mas não chega nele
            else:
                unidade_direcao = vetor_direcao / distancia_ate_destino
                self.definir_posicao_continua(
                    self.posicao + (unidade_direcao * distancia_restante_no_frame)
                )
                distancia_restante_no_frame = 0

        return tuple(self.posicao)


class RandomWaypointModel(MobilityModel):
    """
    Modelo de Mobilidade Random Waypoint (RWP).
    O UE escolhe um destino aleatório (waypoint) dentro de limites X e Y,
    viaja até lá e, ao chegar, espera um 'pause_time'.
    """
    def __init__(self, posicao_inicial: tuple, velocidade: float, 
                 limite_mapa: list = [10000.0, 10000.0], pause_time_max: float = 0.0):
        super().__init__(posicao_inicial, velocidade)
        
        # limite_mapa agora é tratado como [limite_x, limite_y]
        self.limite_mapa = limite_mapa 
        self.v_min = velocidade
        self.v_max = velocidade
        self.pause_time_max = pause_time_max
        
        self.tempo_pausa_restante = 0.0
        self.waypoint_atual = None
        self._escolher_novo_waypoint()

    def _escolher_novo_waypoint(self):
        """Sorteia um novo destino respeitando os limites X e Y, velocidade e tempo de pausa."""
        # 1. Sorteia destino usando os índices da lista: 0 para X e 1 para Y
        x = random.uniform(0, self.limite_mapa[0])
        y = random.uniform(0, self.limite_mapa[1])
        self.waypoint_atual = self.quantizar_ponto((x, y))
        self.registrar_novo_destino()
        
        # 2. Sorteia nova velocidade para este trajeto
        self.velocidade = random.uniform(self.v_min, self.v_max)
        
        # 3. Define a direção em direção ao novo waypoint
        self.definir_direcao(tuple(self.waypoint_atual))
        
        # 4. Sorteia tempo de pausa (opcional)
        self.tempo_pausa_restante = random.uniform(0, self.pause_time_max)

    def atualizar_posicao(self, delta_t: float) -> tuple:
        # Se estiver em tempo de pausa, apenas decrementa o cronômetro
        if self.tempo_pausa_restante > 0:
            self.tempo_pausa_restante -= delta_t
            return tuple(self.posicao)

        # Distância que o UE pode percorrer neste frame
        distancia_total_frame = self.velocidade * delta_t
        
        while distancia_total_frame > 0:
            vetor_ate_waypoint = self.waypoint_atual - self.posicao
            distancia_ate_waypoint = np.linalg.norm(vetor_ate_waypoint)

            # Caso 1: Chega no waypoint dentro deste frame
            if distancia_total_frame >= distancia_ate_waypoint:
                self.posicao = self.waypoint_atual
                distancia_total_frame -= distancia_ate_waypoint
                
                # Chegou no destino: escolhe o próximo e entra em pausa
                self._escolher_novo_waypoint()
                
                # Se houver tempo de pausa, o movimento para por este frame
                if self.tempo_pausa_restante > 0:
                    break
            
            # Caso 2: Se move em direção ao waypoint mas não chega nele
            else:
                self.definir_posicao_continua(self.posicao + (self.direcao * distancia_total_frame))
                distancia_total_frame = 0

        return tuple(self.posicao)


class SignalGuaranteedRWPModel(MobilityModel):
    """
    Modelo RWP que garante cobertura de sinal em todos os waypoints sorteados.

    O universo de pontos candidatos é definido pela BoundingBox fornecida —
    calculada geometricamente a partir da intersecção dos círculos de cobertura
    das torres. Cada candidato ainda é validado por RSRP real antes de ser aceito,
    eliminando os cantos da bbox que possam estar em zonas mortas.
    """

    _MAX_TENTATIVAS = 50

    def __init__(self, posicao_inicial: tuple, velocidade: float,
                 torres: list, limite_critico: float, bbox):
        super().__init__(posicao_inicial, velocidade)
        self.torres = torres
        self.limite_critico = limite_critico
        self.bbox = bbox # Inicializa o gerador de números aleatórios

        self.waypoint_atual = None
        self._escolher_novo_waypoint()

    def _sortear_candidato(self):
        return (
            random.uniform(self.bbox.x_min, self.bbox.x_max),
            random.uniform(self.bbox.y_min, self.bbox.y_max),
        )

    def _tem_sinal(self, x: float, y: float) -> bool:
        """Retorna True se ao menos uma torre cobre (x, y) acima do limiar crítico."""
        return any(
            t.calcular_sinal_recebido((x, y)) >= self.limite_critico
            for t in self.torres
        )

    def _escolher_novo_waypoint(self):
        """
        Sorteia candidatos dentro da BoundingBox e aceita o primeiro com sinal
        válido. Se nenhum passar em _MAX_TENTATIVAS, usa o de melhor RSRP.
        """
        melhor_pos = None
        melhor_rsrp = -math.inf
        #random.seed(42)

        for _ in range(self._MAX_TENTATIVAS):
            x, y = self._sortear_candidato()

            rsrp_max = max(t.calcular_sinal_recebido((x, y)) for t in self.torres)

            if rsrp_max > melhor_rsrp:
                melhor_rsrp = rsrp_max
                melhor_pos = self.quantizar_ponto((x, y))

            if rsrp_max >= self.limite_critico:
                self.waypoint_atual = self.quantizar_ponto((x, y))
                self.registrar_novo_destino()
                self.definir_direcao(tuple(self.waypoint_atual))
                return

        # Fallback: melhor ponto encontrado (evita loop infinito)
        self.waypoint_atual = melhor_pos
        
        self.registrar_novo_destino()
        self.definir_direcao(tuple(self.waypoint_atual))

    def atualizar_posicao(self, delta_t: float) -> tuple:
        distancia_total = self.velocidade * delta_t
        vetor = self.waypoint_atual - self.posicao
        distancia_restante = np.linalg.norm(vetor)

        if distancia_total >= distancia_restante:
            self.posicao = self.waypoint_atual
            self._escolher_novo_waypoint()
        else:
            self.definir_posicao_continua(self.posicao + (self.direcao * distancia_total))

        return tuple(self.posicao)


class LinearSignalGuaranteedRWPModel(SignalGuaranteedRWPModel):
    """
    Variante linear do RWP com garantia de sinal.

    Os waypoints sao sorteados apenas sobre a reta definida pelas duas primeiras
    torres, limitados ao trecho dessa reta que cruza a BoundingBox disponivel.
    """

    def __init__(self, posicao_inicial: tuple, velocidade: float,
                 torres: list, limite_critico: float, bbox):
        if len(torres) < 2:
            raise ValueError("O modelo linear requer ao menos duas torres.")
        self._ponto_reta = np.array(torres[0].posicao, dtype=float)
        self._vetor_reta = np.array(torres[1].posicao, dtype=float) - self._ponto_reta
        self._t_min, self._t_max = self._calcular_intervalo_na_bbox(bbox)
        super().__init__(posicao_inicial, velocidade, torres, limite_critico, bbox)

    def _calcular_intervalo_na_bbox(self, bbox):
        vx, vy = float(self._vetor_reta[0]), float(self._vetor_reta[1])
        px, py = float(self._ponto_reta[0]), float(self._ponto_reta[1])

        if abs(vx) < 1e-12 and abs(vy) < 1e-12:
            raise ValueError("As duas torres usadas para definir a reta nao podem coincidir.")

        limites = []
        for origem, direcao, minimo, maximo in (
            (px, vx, bbox.x_min, bbox.x_max),
            (py, vy, bbox.y_min, bbox.y_max),
        ):
            if abs(direcao) < 1e-12:
                if origem < minimo or origem > maximo:
                    raise ValueError("A reta entre as torres nao cruza a BoundingBox.")
                limites.append((-math.inf, math.inf))
            else:
                t0 = (minimo - origem) / direcao
                t1 = (maximo - origem) / direcao
                limites.append((min(t0, t1), max(t0, t1)))

        t_min = max(limite[0] for limite in limites)
        t_max = min(limite[1] for limite in limites)
        if t_min > t_max:
            raise ValueError("Nao existe trecho valido da reta dentro da BoundingBox.")
        return t_min, t_max

    def _sortear_candidato(self):
        t = random.uniform(self._t_min, self._t_max)
        ponto = self._ponto_reta + (self._vetor_reta * t)
        ponto_q = self.quantizar_ponto((float(ponto[0]), float(ponto[1])))
        return float(ponto_q[0]), float(ponto_q[1])


class ManualWaypointModel(MobilityModel):
    """
    Modelo manual por waypoints.

    O usuário fornece cada destino manualmente. Ao chegar, o modelo entra em
    espera até receber novas coordenadas válidas dentro da BoundingBox do RWP.
    """

    def __init__(self, posicao_inicial: tuple, velocidade: float, bbox):
        super().__init__(posicao_inicial, velocidade)
        self.bbox = bbox
        self.waypoint_atual = None
        self.destinos_pendentes = []
        self.aguardando_novo_destino = True
        self.destino_alcancado_neste_passo = False

    def coordenada_valida(self, x: float, y: float) -> bool:
        return self.bbox.contem(x, y)

    def _ativar_proximo_destino(self) -> bool:
        if not self.destinos_pendentes:
            self.waypoint_atual = None
            self.aguardando_novo_destino = True
            return False

        x, y = self.destinos_pendentes.pop(0)
        self.waypoint_atual = self.quantizar_ponto((x, y))
        self.definir_direcao(tuple(self.waypoint_atual))
        self.aguardando_novo_destino = False
        self.destino_alcancado_neste_passo = False
        self.registrar_novo_destino()
        return True

    def adicionar_destino(self, x: float, y: float):
        if not self.coordenada_valida(x, y):
            raise ValueError("Destino fora da BoundingBox de disponibilidade do RWP.")

        ponto = self.quantizar_ponto((x, y))
        self.destinos_pendentes.append((float(ponto[0]), float(ponto[1])))
        if self.aguardando_novo_destino or self.waypoint_atual is None:
            self._ativar_proximo_destino()

    def definir_novo_destino(self, x: float, y: float):
        self.adicionar_destino(x, y)

    def consumir_evento_destino_alcancado(self) -> bool:
        chegou = self.destino_alcancado_neste_passo
        self.destino_alcancado_neste_passo = False
        return chegou

    def atualizar_posicao(self, delta_t: float) -> tuple:
        if self.aguardando_novo_destino or self.waypoint_atual is None:
            return tuple(self.posicao)

        distancia_total = self.velocidade * delta_t

        while distancia_total > 0 and self.waypoint_atual is not None:
            vetor = self.waypoint_atual - self.posicao
            distancia_restante = np.linalg.norm(vetor)

            if distancia_restante <= 1e-9 or distancia_total >= distancia_restante:
                self.posicao = self.waypoint_atual
                distancia_total -= distancia_restante

                if not self._ativar_proximo_destino():
                    self.aguardando_novo_destino = True
                    self.destino_alcancado_neste_passo = True
                    break
            else:
                self.definir_posicao_continua(self.posicao + (self.direcao * distancia_total))
                distancia_total = 0

        return tuple(self.posicao)
