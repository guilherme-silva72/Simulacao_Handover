import math
import numpy as np


class Calculadora:
    """Centraliza os calculos geometricos do handover e do ping-pong.

    A classe serve como a fonte unica de verdade para duas leituras do
    problema:

    - a leitura linear, em que a UE so pode se mover na reta entre as duas
      torres;
    - a leitura 2D, em que a UE pode ocupar qualquer ponto discreto da
      ``BoundingBox``.

    A partir das torres, da velocidade da UE, do tempo critico de ping-pong e
    do deslocamento espacial equivalente ao TTT, a calculadora precomputa:

    - os pontos e intervalos de handover na reta;
    - as faixas lineares de ``P1`` e ``P2``;
    - as curvas de handover em 2D;
    - as mascaras exatas de ``P1`` e das regioes de retorno;
    - as intersecoes locais usadas para desenhar o ``P2`` de um ponto clicado.
    """

    def __init__(self, torres, velocidade_ue, tempo_critico_ping_pong, bbox, ttt_a3=0.0):
        """Inicializa a calculadora e precomputa as regioes derivadas.

        Args:
            torres: Sequencia com pelo menos duas torres, usadas como origem e
                destino do estudo de handover.
            velocidade_ue: Velocidade da UE em m/s.
            tempo_critico_ping_pong: Janela critica de retorno usada no estudo
                de ping-pong.
            bbox: ``BoundingBox`` que limita a area valida do modelo 2D.
            ttt_a3: TTT convertido em segundos, tratado como atraso espacial
                equivalente ao longo do deslocamento da UE.
        """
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
        self.descricoes_handover_2d = self._calcular_descricoes_handover_2d()
        self.regioes_ping_pong_2d = self._calcular_regioes_ping_pong_2d()

    def obter_orcamento_retorno(self):
        """Retorna a distancia ainda disponivel para o retorno de ping-pong.

        O valor corresponde a ``v * T`` menos a distancia entre o handover de
        ida e o handover de volta. Se o resultado for negativo, o metodo
        devolve ``0.0``.
        """
        handover_para_torre_0, handover_para_torre_1 = self.intervalo_handover_retorno
        return max(
            0.0,
            (self.velocidade_ue * self.tempo_critico_ping_pong)
            - (handover_para_torre_1 - handover_para_torre_0),
        )

    def obter_faixas_p1_na_reta(self):
        """Calcula as faixas lineares exatas de ``P1``.

        Returns:
            Uma tupla com duas faixas ``(inicio, fim)`` na reta entre as
            torres. A primeira corresponde ao lado esquerdo e a segunda ao lado
            direito. Quando nao existe retorno possivel, devolve ``tuple()``.
        """
        orcamento_retorno = self.obter_orcamento_retorno()
        if orcamento_retorno <= 0:
            return tuple()

        distancia_inicio = self._distancia_reta_inicio()
        distancia_fim = self._distancia_reta_fim()
        handover_para_torre_0, handover_para_torre_1 = self.intervalo_handover_retorno

        return (
            (
                max(distancia_inicio, handover_para_torre_0 - orcamento_retorno),
                min(distancia_fim, handover_para_torre_0),
            ),
            (
                max(distancia_inicio, handover_para_torre_1),
                min(distancia_fim, handover_para_torre_1 + orcamento_retorno),
            ),
        )

    def classificar_area_p1(self, ponto):
        """Classifica um ponto da reta como pertencente ao ``P1`` linear.

        Args:
            ponto: Ponto cartesiano projetavel na reta entre as torres.

        Returns:
            ``"esquerda"`` quando o ponto cai no ``P1`` do lado esquerdo,
            ``"direita"`` quando cai no lado direito, ou ``None`` quando o
            ponto nao pertence a ``P1``.
        """
        distancia = self._projetar_distancia_na_reta(ponto)
        faixas = self.obter_faixas_p1_na_reta()
        if not faixas:
            return None

        esquerda, direita = faixas
        if esquerda[0] <= distancia <= esquerda[1]:
            return "esquerda"
        if direita[0] <= distancia <= direita[1]:
            return "direita"
        return None

    def obter_faixas_p2_na_reta(self):
        """Retorna as faixas lineares possiveis de ``P2``.

        Essas faixas correspondem aos destinos de retorno que ainda podem ser
        alcancados dentro da janela critica de ping-pong no modelo linear.
        """
        segmentos = self.segmentos_destino_ping_pong
        if not segmentos:
            return tuple()

        faixas = []
        origem = self.torres[0].posicao
        for ponto_inicio, ponto_fim in segmentos:
            faixas.append(
                (
                    self._projetar_distancia_na_reta(ponto_inicio, origem),
                    self._projetar_distancia_na_reta(ponto_fim, origem),
                )
            )
        return tuple(faixas)

    def obter_segmentos_p1_2d(self):
        """Retorna os segmentos horizontais que compoem o ``P1`` 2D total."""
        return self.regioes_ping_pong_2d["p1_segmentos"]

    def obter_segmentos_p1_2d_por_direcao(self):
        """Retorna os segmentos de ``P1`` separados por sentido de handover."""
        return self.regioes_ping_pong_2d["p1_segmentos_por_direcao"]

    def obter_segmentos_dilatacao_retorno_por_direcao(self):
        """Retorna os segmentos da zona de onde ainda e possivel retornar.

        Aqui "dilatacao de retorno" deve ser lida de forma intuitiva como a
        regiao do plano de onde ainda da para alcancar a regiao de retorno
        dentro de ``v * T``.
        """
        return self.regioes_ping_pong_2d["dilatacao_retorno_segmentos_por_direcao"]

    def obter_segmentos_p2_2d_por_direcao(self):
        """Retorna os segmentos 2D de ``P2`` por sentido."""
        return self.regioes_ping_pong_2d["p2_segmentos_por_direcao"]

    def obter_descricoes_handover_2d(self):
        """Retorna as descricoes geometricas das fronteiras de handover 2D.

        As descricoes podem ser linhas ou circulos de Apolonio, dependendo do
        caso geometrico gerado pela histerese.
        """
        return self.descricoes_handover_2d

    def obter_descricoes_offset_p1_2d(self):
        """Retorna curvas auxiliares de offset usadas para interpretar ``P1``.

        Essas curvas nao substituem o ``P1`` exato por mascara; elas servem
        como leitura visual da largura util depois da fronteira de handover.
        """
        offset = self.obter_orcamento_retorno()
        descricoes = {}
        for direcao, descricao in self.descricoes_handover_2d.items():
            if descricao["tipo"] != "circulo":
                descricoes[direcao] = dict(descricao)
                if descricao["tipo"] == "linha":
                    deslocamento = -offset if descricao["lado_alvo"] == "direita" else offset
                    descricoes[direcao]["x"] = descricao["x"] + deslocamento
                continue

            nova = dict(descricao)
            nova["raio"] = max(
                0.0,
                descricao["raio"] - offset if descricao["alvo_dentro"] else descricao["raio"] + offset,
            )
            descricoes[direcao] = nova
        return descricoes

    def obter_descricoes_offset_p2_2d_por_direcao(self):
        """Retorna curvas auxiliares de offset associadas a ``P2`` por sentido."""
        descricoes_offset_p1 = self.obter_descricoes_offset_p1_2d()
        return {
            "t0_para_t1": {
                "handover_retorno": self.descricoes_handover_2d["t1_para_t0"],
                "offset_externo": descricoes_offset_p1["t1_para_t0"],
            },
            "t1_para_t0": {
                "handover_retorno": self.descricoes_handover_2d["t0_para_t1"],
                "offset_externo": descricoes_offset_p1["t0_para_t1"],
            },
        }

    def obter_descricoes_offset_p2_medio_2d_por_direcao(self):
        """Retorna descricoes equivalentes para o ``P2`` medio por sentido."""
        return self.regioes_ping_pong_2d["p2_medio_descricoes_por_direcao"]

    def obter_descricoes_representativas_p1_2d(self):
        """Calcula curvas medias representativas dentro da banda de ``P1``."""
        descricoes = {}
        descricoes_offset = self.obter_descricoes_offset_p1_2d()
        for direcao, descricao_handover in self.descricoes_handover_2d.items():
            descricoes[direcao] = self._descricao_media_geometrica(
                descricao_handover,
                descricoes_offset[direcao],
            )
        return descricoes

    def obter_descricoes_intuitivas_p2_2d_por_direcao(self):
        """Retorna uma leitura visual intuitiva de ``P2`` por sentido.

        Essa construcao usa a curva representativa central de ``P1`` do lado
        oposto como uma forma visual mais facil de ler do que a uniao de todas
        as intersecoes locais.
        """
        descricoes_p1 = self.obter_descricoes_representativas_p1_2d()
        return {
            "t0_para_t1": descricoes_p1["t1_para_t0"],
            "t1_para_t0": descricoes_p1["t0_para_t1"],
        }

    def obter_circulos_acao_ue_media_por_direcao(self):
        """Retorna circulos de alcance medio da UE para cada sentido."""
        return self.regioes_ping_pong_2d["circulos_acao_ue_media_por_direcao"]

    def classificar_ponto_p1_2d(self, ponto):
        """Classifica um ponto da BoundingBox como ``P1`` de algum sentido.

        Args:
            ponto: Coordenada discreta ou quasi-discreta na BoundingBox.

        Returns:
            ``"t0_para_t1"``, ``"t1_para_t0"`` ou ``None``.
        """
        for direcao, mascara in self.regioes_ping_pong_2d["p1_masks_por_direcao"].items():
            if self._ponto_em_mascara(ponto, mascara):
                return direcao
        return None

    def ponto_em_regiao_retorno(self, direcao, ponto):
        """Verifica se um ponto pertence a regiao valida de retorno.

        Essa regiao representa o lado em que a UE precisa estar para confirmar
        o handover oposto daquele sentido.
        """
        mascara = self.regioes_ping_pong_2d["regioes_retorno_por_direcao"][direcao]
        return self._ponto_em_mascara(ponto, mascara)

    def ponto_em_p1_direcao(self, direcao, ponto):
        """Verifica se um ponto pertence ao ``P1`` de um sentido especifico."""
        mascara = self.regioes_ping_pong_2d["p1_masks_por_direcao"][direcao]
        return self._ponto_em_mascara(ponto, mascara)

    def _ponto_em_mascara(self, ponto, mascara):
        x, y = ponto
        xs = self.regioes_ping_pong_2d["xs"]
        ys = self.regioes_ping_pong_2d["ys"]
        x0 = int(xs[0])
        y0 = int(ys[0])

        candidatos_x = sorted(
            {
                int(math.floor(x)) - x0,
                int(round(x)) - x0,
                int(math.ceil(x)) - x0,
            }
        )
        candidatos_y = sorted(
            {
                int(math.floor(y)) - y0,
                int(round(y)) - y0,
                int(math.ceil(y)) - y0,
            }
        )
        for iy in candidatos_y:
            if iy < 0 or iy >= len(ys):
                continue
            for ix in candidatos_x:
                if ix < 0 or ix >= len(xs):
                    continue
                if bool(mascara[iy, ix]):
                    return True
        return False

    def obter_intersecao_p2_para_ponto_p1(self, ponto):
        """Calcula o ``P2`` exato associado a um ponto de ``P1``.

        Para o ponto informado, o metodo monta o disco de raio ``v * T`` e
        retorna a intersecao desse disco com a regiao valida de retorno do
        sentido correspondente. Esse resultado e o que a GUI destaca em verde
        no modo de inspecao.

        Args:
            ponto: Ponto clicado ou selecionado na BoundingBox.

        Returns:
            Dicionario com:
            - ``direcao``: sentido identificado para o ponto;
            - ``circulo``: centro e raio do alcance da UE;
            - ``segmentos_intersecao``: segmentos horizontais da area verde.
        """
        direcao = self.classificar_ponto_p1_2d(ponto)
        xs = self.regioes_ping_pong_2d["xs"]
        ys = self.regioes_ping_pong_2d["ys"]
        grid_x, grid_y = np.meshgrid(xs.astype(np.float32), ys.astype(np.float32), indexing="xy")
        x, y = float(ponto[0]), float(ponto[1])
        raio = self.velocidade_ue * self.tempo_critico_ping_pong
        mascara_circulo = ((grid_x - x) ** 2) + ((grid_y - y) ** 2) <= (raio * raio)
        if direcao is None:
            mascara_intersecao = np.zeros_like(mascara_circulo, dtype=bool)
        else:
            mascara_retorno = self.regioes_ping_pong_2d["regioes_retorno_por_direcao"][direcao]
            mascara_intersecao = mascara_circulo & mascara_retorno

        return {
            "direcao": direcao,
            "circulo": {"centro_x": x, "centro_y": y, "raio": raio},
            "segmentos_intersecao": self._mascara_para_segmentos_horizontais(mascara_intersecao, xs, ys),
        }

    def _calcular_circulo_apolonio_2d(self, torre_origem, torre_destino, margem_a3):
        modelo = torre_origem.propagation_model
        coef_b = 44.9 - 6.55 * math.log10(modelo.hb)
        razao_distancias = 10 ** (margem_a3 / coef_b)

        if abs(razao_distancias - 1.0) < 1e-9:
            return None

        x_origem, y_origem = map(float, torre_origem.posicao)
        x_destino, y_destino = map(float, torre_destino.posicao)
        k2 = razao_distancias ** 2
        denominador = 1.0 - k2

        centro_x = (x_origem - (k2 * x_destino)) / denominador
        centro_y = (y_origem - (k2 * y_destino)) / denominador
        distancia_torres = math.dist((x_origem, y_origem), (x_destino, y_destino))
        raio = abs(razao_distancias * distancia_torres / denominador)
        return centro_x, centro_y, raio

    def _descrever_regiao_handover_2d(self, torre_origem, torre_destino):
        margem_a3 = min(torre_origem.margem_A3, torre_destino.margem_A3)
        atraso_ttt = self.velocidade_ue * self.ttt_a3
        circulo = self._calcular_circulo_apolonio_2d(torre_origem, torre_destino, margem_a3)

        if circulo is None:
            x_origem = float(torre_origem.posicao[0])
            x_destino = float(torre_destino.posicao[0])
            x_meio = (x_origem + x_destino) / 2.0
            if x_destino > x_origem:
                return {"tipo": "linha", "x": x_meio + atraso_ttt, "lado_alvo": "direita"}
            return {"tipo": "linha", "x": x_meio - atraso_ttt, "lado_alvo": "esquerda"}

        centro_x, centro_y, raio_base = circulo
        distancia_destino = math.dist((centro_x, centro_y), torre_destino.posicao)
        alvo_dentro = distancia_destino <= raio_base
        raio_efetivo = raio_base - atraso_ttt if alvo_dentro else raio_base + atraso_ttt
        raio_efetivo = max(0.0, raio_efetivo)
        return {
            "tipo": "circulo",
            "centro_x": centro_x,
            "centro_y": centro_y,
            "raio": raio_efetivo,
            "alvo_dentro": alvo_dentro,
        }

    def _calcular_descricoes_handover_2d(self):
        return {
            "t0_para_t1": self._descrever_regiao_handover_2d(self.torres[0], self.torres[1]),
            "t1_para_t0": self._descrever_regiao_handover_2d(self.torres[1], self.torres[0]),
        }

    def _grade_bbox_discreta(self):
        xs = np.arange(int(math.ceil(self.bbox.x_min - 1e-9)), int(math.floor(self.bbox.x_max + 1e-9)) + 1)
        ys = np.arange(int(math.ceil(self.bbox.y_min - 1e-9)), int(math.floor(self.bbox.y_max + 1e-9)) + 1)
        return xs, ys

    def _mascara_regiao_alvo(self, descricao, grid_x, grid_y):
        if descricao["tipo"] == "linha":
            if descricao["lado_alvo"] == "direita":
                return grid_x >= descricao["x"]
            return grid_x <= descricao["x"]

        dist2 = ((grid_x - descricao["centro_x"]) ** 2) + ((grid_y - descricao["centro_y"]) ** 2)
        raio2 = descricao["raio"] ** 2
        if descricao["alvo_dentro"]:
            return dist2 <= raio2
        return dist2 >= raio2

    def _kernel_disco(self, raio):
        r = int(max(0, math.floor(raio)))
        eixo = np.arange(-r, r + 1)
        grid_x, grid_y = np.meshgrid(eixo, eixo, indexing="xy")
        return ((grid_x * grid_x) + (grid_y * grid_y)) <= (raio * raio)

    def _convoluir_mascara_com_kernel_disco(self, mascara, raio):
        if raio <= 0:
            return mascara.astype(np.float32)

        kernel = self._kernel_disco(raio).astype(np.float32)
        mascara_f = mascara.astype(np.float32)
        shape = (
            mascara.shape[0] + kernel.shape[0] - 1,
            mascara.shape[1] + kernel.shape[1] - 1,
        )
        fft_mascara = np.fft.rfftn(mascara_f, shape)
        fft_kernel = np.fft.rfftn(kernel, shape)
        convolucao = np.fft.irfftn(fft_mascara * fft_kernel, shape)
        inicio_y = kernel.shape[0] // 2
        inicio_x = kernel.shape[1] // 2
        fim_y = inicio_y + mascara.shape[0]
        fim_x = inicio_x + mascara.shape[1]
        return convolucao[inicio_y:fim_y, inicio_x:fim_x]

    def _dilatar_mascara(self, mascara, raio):
        if raio <= 0:
            return mascara.copy()

        return self._convoluir_mascara_com_kernel_disco(mascara, raio) > 0.5

    def _descricao_offset_por_distancia(self, descricao, distancia):
        if descricao["tipo"] == "linha":
            deslocamento = distancia if descricao["lado_alvo"] == "direita" else -distancia
            nova = dict(descricao)
            nova["x"] = descricao["x"] + deslocamento
            return nova

        nova = dict(descricao)
        if descricao["alvo_dentro"]:
            nova["raio"] = max(0.0, descricao["raio"] - distancia)
        else:
            nova["raio"] = descricao["raio"] + distancia
        return nova

    def _descricao_media_geometrica(self, descricao_a, descricao_b):
        if descricao_a["tipo"] != descricao_b["tipo"]:
            raise ValueError("Descricoes geometricas incompativeis para media.")

        if descricao_a["tipo"] == "linha":
            nova = dict(descricao_a)
            nova["x"] = (float(descricao_a["x"]) + float(descricao_b["x"])) / 2.0
            return nova

        nova = dict(descricao_a)
        nova["centro_x"] = (float(descricao_a["centro_x"]) + float(descricao_b["centro_x"])) / 2.0
        nova["centro_y"] = (float(descricao_a["centro_y"]) + float(descricao_b["centro_y"])) / 2.0
        nova["raio"] = (float(descricao_a["raio"]) + float(descricao_b["raio"])) / 2.0
        return nova

    def _mascara_banda_offset(self, descricao_base, distancia, grid_x, grid_y):
        if distancia <= 0:
            return np.zeros_like(grid_x, dtype=bool)

        descricao_offset = self._descricao_offset_por_distancia(descricao_base, distancia)
        mascara_base = self._mascara_regiao_alvo(descricao_base, grid_x, grid_y)
        mascara_offset = self._mascara_regiao_alvo(descricao_offset, grid_x, grid_y)

        if descricao_base["tipo"] == "linha":
            return mascara_offset & (~mascara_base)

        if descricao_base["alvo_dentro"]:
            return mascara_base & (~mascara_offset)
        return mascara_offset & (~mascara_base)

    def _ponto_na_regiao_alvo(self, descricao, ponto):
        x, y = float(ponto[0]), float(ponto[1])
        if descricao["tipo"] == "linha":
            if descricao["lado_alvo"] == "direita":
                return x >= float(descricao["x"])
            return x <= float(descricao["x"])

        dist2 = ((x - float(descricao["centro_x"])) ** 2) + ((y - float(descricao["centro_y"])) ** 2)
        raio2 = float(descricao["raio"]) ** 2
        if descricao["alvo_dentro"]:
            return dist2 <= raio2
        return dist2 >= raio2

    def _ponto_na_banda_entre_descricoes(self, descricao_base, descricao_offset, ponto):
        base = self._ponto_na_regiao_alvo(descricao_base, ponto)
        offset = self._ponto_na_regiao_alvo(descricao_offset, ponto)

        if descricao_base["tipo"] == "linha":
            return offset and (not base)

        if descricao_base["alvo_dentro"]:
            return base and (not offset)
        return offset and (not base)

    def _intersecoes_descricao_na_linha_horizontal(self, descricao, y):
        if descricao["tipo"] == "linha":
            return (float(descricao["x"]),)

        delta_y = float(y) - float(descricao["centro_y"])
        termo = (descricao["raio"] ** 2) - (delta_y ** 2)
        if termo < 0:
            return tuple()

        delta_x = math.sqrt(max(0.0, termo))
        centro_x = float(descricao["centro_x"])
        return (centro_x - delta_x, centro_x + delta_x)

    def _x_central_torres(self):
        return (float(self.torres[0].posicao[0]) + float(self.torres[1].posicao[0])) / 2.0

    def _y_central_torres(self):
        return (float(self.torres[0].posicao[1]) + float(self.torres[1].posicao[1])) / 2.0

    def _selecionar_intersecao_por_lado(self, descricao, y, lado):
        intersecoes = self._intersecoes_descricao_na_linha_horizontal(descricao, y)
        if not intersecoes:
            return None

        x_centro = self._x_central_torres()
        if lado == "direita":
            candidatos = [x for x in intersecoes if x >= x_centro]
            return min(candidatos) if candidatos else max(intersecoes)

        candidatos = [x for x in intersecoes if x <= x_centro]
        return max(candidatos) if candidatos else min(intersecoes)

    def _calcular_circulos_acao_ue_media(self):
        y_central = self._y_central_torres()
        raio = self.velocidade_ue * self.tempo_critico_ping_pong
        descricoes_handover = self.descricoes_handover_2d
        descricoes_p1 = self.obter_descricoes_representativas_p1_2d()
        lados = {"t0_para_t1": "direita", "t1_para_t0": "esquerda"}

        circulos = {}
        for direcao, lado in lados.items():
            x_handover = self._selecionar_intersecao_por_lado(descricoes_handover[direcao], y_central, lado)
            x_p1 = self._selecionar_intersecao_por_lado(descricoes_p1[direcao], y_central, lado)
            if x_handover is None or x_p1 is None:
                continue
            circulos[direcao] = {
                "centro_x": (x_handover + x_p1) / 2.0,
                "centro_y": y_central,
                "raio": raio,
            }
        return circulos

    def _calcular_offset_equivalente_por_area_media(self, descricao_base, area_media_alvo, grid_x, grid_y):
        if area_media_alvo <= 0:
            return self._descricao_offset_por_distancia(descricao_base, 0.0), 0.0

        melhor_descricao = self._descricao_offset_por_distancia(descricao_base, 0.0)
        melhor_distancia = 0.0
        menor_erro = float("inf")

        low = 0.0
        high = self.velocidade_ue * self.tempo_critico_ping_pong
        for _ in range(32):
            meio = (low + high) / 2.0
            mascara_banda = self._mascara_banda_offset(descricao_base, meio, grid_x, grid_y)
            area_meio = float(np.count_nonzero(mascara_banda))
            erro = abs(area_meio - area_media_alvo)
            if erro < menor_erro:
                menor_erro = erro
                melhor_descricao = self._descricao_offset_por_distancia(descricao_base, meio)
                melhor_distancia = meio
            if area_meio < area_media_alvo:
                low = meio
            else:
                high = meio

        return melhor_descricao, melhor_distancia

    def _mascara_para_segmentos_horizontais(self, mascara, xs, ys):
        segmentos = []
        for idx_y, y in enumerate(ys):
            linha = mascara[idx_y]
            inicio = None
            for idx_x, ativo in enumerate(linha):
                if ativo and inicio is None:
                    inicio = idx_x
                elif not ativo and inicio is not None:
                    segmentos.append((float(xs[inicio]), float(xs[idx_x - 1]), float(y)))
                    inicio = None
            if inicio is not None:
                segmentos.append((float(xs[inicio]), float(xs[len(xs) - 1]), float(y)))
        return segmentos

    def _calcular_regioes_ping_pong_2d(self):
        xs, ys = self._grade_bbox_discreta()
        grid_x, grid_y = np.meshgrid(xs.astype(np.float32), ys.astype(np.float32), indexing="xy")
        raio_retorno = self.velocidade_ue * self.tempo_critico_ping_pong

        desc_t0_t1 = self.descricoes_handover_2d["t0_para_t1"]
        desc_t1_t0 = self.descricoes_handover_2d["t1_para_t0"]

        regiao_t0_t1 = self._mascara_regiao_alvo(desc_t0_t1, grid_x, grid_y)
        regiao_t1_t0 = self._mascara_regiao_alvo(desc_t1_t0, grid_x, grid_y)
        dilatacao_retorno_t0_t1 = self._dilatar_mascara(regiao_t1_t0, raio_retorno)
        dilatacao_retorno_t1_t0 = self._dilatar_mascara(regiao_t0_t1, raio_retorno)

        p1_t0_t1 = regiao_t0_t1 & dilatacao_retorno_t0_t1
        p1_t1_t0 = regiao_t1_t0 & dilatacao_retorno_t1_t0

        p2_t0_t1 = regiao_t1_t0 & self._dilatar_mascara(p1_t0_t1, raio_retorno)
        p2_t1_t0 = regiao_t0_t1 & self._dilatar_mascara(p1_t1_t0, raio_retorno)

        contagem_p2_t0_t1 = self._convoluir_mascara_com_kernel_disco(regiao_t1_t0, raio_retorno)
        contagem_p2_t1_t0 = self._convoluir_mascara_com_kernel_disco(regiao_t0_t1, raio_retorno)

        area_media_p2_t0_t1 = float(contagem_p2_t0_t1[p1_t0_t1].mean()) if np.any(p1_t0_t1) else 0.0
        area_media_p2_t1_t0 = float(contagem_p2_t1_t0[p1_t1_t0].mean()) if np.any(p1_t1_t0) else 0.0

        descricao_p2_t0_t1, offset_p2_t0_t1 = self._calcular_offset_equivalente_por_area_media(
            desc_t1_t0,
            area_media_p2_t0_t1,
            grid_x,
            grid_y,
        )
        descricao_p2_t1_t0, offset_p2_t1_t0 = self._calcular_offset_equivalente_por_area_media(
            desc_t0_t1,
            area_media_p2_t1_t0,
            grid_x,
            grid_y,
        )

        return {
            "xs": xs,
            "ys": ys,
            "p1_mask": p1_t0_t1 | p1_t1_t0,
            "p1_segmentos": self._mascara_para_segmentos_horizontais(p1_t0_t1 | p1_t1_t0, xs, ys),
            "p1_masks_por_direcao": {
                "t0_para_t1": p1_t0_t1,
                "t1_para_t0": p1_t1_t0,
            },
            "p1_segmentos_por_direcao": {
                "t0_para_t1": self._mascara_para_segmentos_horizontais(p1_t0_t1, xs, ys),
                "t1_para_t0": self._mascara_para_segmentos_horizontais(p1_t1_t0, xs, ys),
            },
            "dilatacao_retorno_masks_por_direcao": {
                "t0_para_t1": dilatacao_retorno_t0_t1,
                "t1_para_t0": dilatacao_retorno_t1_t0,
            },
            "dilatacao_retorno_segmentos_por_direcao": {
                "t0_para_t1": self._mascara_para_segmentos_horizontais(dilatacao_retorno_t0_t1, xs, ys),
                "t1_para_t0": self._mascara_para_segmentos_horizontais(dilatacao_retorno_t1_t0, xs, ys),
            },
            "p2_masks_por_direcao": {
                "t0_para_t1": p2_t0_t1,
                "t1_para_t0": p2_t1_t0,
            },
            "regioes_retorno_por_direcao": {
                "t0_para_t1": regiao_t1_t0,
                "t1_para_t0": regiao_t0_t1,
            },
            "p2_segmentos_por_direcao": {
                "t0_para_t1": self._mascara_para_segmentos_horizontais(p2_t0_t1, xs, ys),
                "t1_para_t0": self._mascara_para_segmentos_horizontais(p2_t1_t0, xs, ys),
            },
            "p2_area_media_por_direcao": {
                "t0_para_t1": area_media_p2_t0_t1,
                "t1_para_t0": area_media_p2_t1_t0,
            },
            "p2_medio_offsets_por_direcao": {
                "t0_para_t1": offset_p2_t0_t1,
                "t1_para_t0": offset_p2_t1_t0,
            },
            "p2_medio_descricoes_por_direcao": {
                "t0_para_t1": descricao_p2_t0_t1,
                "t1_para_t0": descricao_p2_t1_t0,
            },
            "circulos_acao_ue_media_por_direcao": self._calcular_circulos_acao_ue_media(),
        }

    def _calcular_segmento_ping_pong(self):
        distancia_inicio = self._distancia_reta_inicio()
        distancia_fim = self._distancia_reta_fim()
        handover_para_torre_0, handover_para_torre_1 = self.intervalo_handover_retorno
        folga_ping_pong = self.obter_orcamento_retorno()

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
        orcamento_retorno = self.obter_orcamento_retorno()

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
        orcamento_retorno = self.obter_orcamento_retorno()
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
