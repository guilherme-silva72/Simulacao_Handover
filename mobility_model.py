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
    Modelo de Caminhada Aleatória (Random Walk). 
    A direção é redefinida aleatoriamente a cada passo, ignorando qualquer destino fixo.
    """
    def __init__(self, posicao_inicial: tuple, velocidade: float):
        super().__init__(posicao_inicial, velocidade)
        
        # Inicializa a direção para um vetor aleatório para começar o movimento.
        angulo_inicial = 2 * np.pi * np.random.rand()
        self.direcao = np.array([np.cos(angulo_inicial), np.sin(angulo_inicial)])

    def definir_direcao(self, destino: tuple = None):
        """
        Redefine a direção para um vetor aleatório (característica do Random Walk).
        O argumento 'destino' é ignorado.
        """
        angulo_aleatorio = 2 * np.pi * np.random.rand()
        self.direcao = np.array([np.cos(angulo_aleatorio), np.sin(angulo_aleatorio)])

    def atualizar_posicao(self, delta_t: float) -> tuple:
        """
        Define uma nova direção aleatória e move o UE com a velocidade definida.
        """
        # 1. Escolhe a nova direção aleatória para o passo atual
        self.definir_direcao()
        
        # 2. Calcula o deslocamento e atualiza a posição
        deslocamento = self.direcao * self.velocidade * delta_t
        self.posicao += deslocamento
        
        return tuple(self.posicao)
    

class StraightLineModel(MobilityModel):
    """
    Mobilidade determinística: o usuário anda sempre em linha reta
    na direção fornecida na construção do modelo.
    """
    def __init__(self, posicao_inicial: tuple, velocidade: float, direcao: tuple):
        super().__init__(posicao_inicial, velocidade)
        # Normaliza a direção
        d = np.array(direcao, dtype=float)
        self.direcao = d / np.linalg.norm(d)

    def atualizar_posicao(self, delta_t: float) -> tuple:
        deslocamento = self.direcao * self.velocidade * delta_t
        self.posicao += deslocamento
        return tuple(self.posicao)