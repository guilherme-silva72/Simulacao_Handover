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
        self._posicao = np.array(posicao_inicial, dtype=float)
        self._velocidade = float(velocidade)  # Unidades por delta_t (e.g., metros/segundo)
        # Direção normalizada (vetor unitário)
        self._direcao = np.array([0.0, 0.0])  

    # --- Propriedades para acesso controlado ---
    @property
    def posicao(self) -> np.ndarray:
        return self._posicao

    @posicao.setter
    def posicao(self, p: tuple):
        self._posicao = np.array(p, dtype=float)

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

    def atualizar_posicao(self, delta_t: float) -> tuple:
        """
        Calcula o deslocamento, aplica-o à posição atual e retorna a nova posição.
        DEVE ser implementado pelas subclasses.
        """
        raise NotImplementedError("O método 'atualizar_posicao' deve ser implementado pela subclasse.")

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
        self.posicao = nova_pos_float
        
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
            self.posicao += (self.direcao * self.velocidade * delta_t)
        else:
            self.posicao = proxima_pos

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
                self.posicao = self.posicao + (unidade_direcao * distancia_restante_no_frame)
                distancia_restante_no_frame = 0

        return tuple(self.posicao)