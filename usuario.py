from measurement_report import MeasurementReport
from mobility_model import SignalGuaranteedRWPModel
from mobility_model import LinearSignalGuaranteedRWPModel
from mobility_model import ManualWaypointModel
class Usuario:
    def __init__(self, *, user_config, torre, limite_critico, bbox, modelo_mobilidade="rwp_codigo"):
        self.id_usuario = user_config.id_usuario
        self.posicao = user_config.posicao_inicial
        self.trajetoria = user_config.trajetoria
        self.velocidade = user_config.velocidade
        self.torre = torre
        self.limite_critico = limite_critico
        self.bbox = bbox
        self.modelo_mobilidade = modelo_mobilidade

        if self.modelo_mobilidade == "manual":
            self.mobility_model = ManualWaypointModel(
                posicao_inicial=user_config.posicao_inicial,
                velocidade=self.velocidade,
                bbox=self.bbox,
            )
        elif self.modelo_mobilidade == "rwp_linear":
            self.mobility_model = LinearSignalGuaranteedRWPModel(
                posicao_inicial=user_config.posicao_inicial,
                velocidade=self.velocidade,
                torres=self.torre,
                limite_critico=self.limite_critico,
                bbox=self.bbox,
            )
        else:
            self.mobility_model = SignalGuaranteedRWPModel(
                posicao_inicial=user_config.posicao_inicial,
                velocidade=self.velocidade,
                torres=self.torre,
                limite_critico=self.limite_critico,
                bbox=self.bbox,
            )
        self.quantidade_novos_destinos = self.mobility_model.contador_novos_destinos
        
        self.ligado_a_celula = user_config.ligado_a_celula_inicial
        self.ultima_celula_id = None

    def mover(self, delta_t):
        self.posicao = self.mobility_model.atualizar_posicao(delta_t)
        self.quantidade_novos_destinos = self.mobility_model.contador_novos_destinos

    def aguarda_destino_manual(self):
        return getattr(self.mobility_model, "aguardando_novo_destino", False)

    def definir_destino_manual(self, x, y):
        if not hasattr(self.mobility_model, "definir_novo_destino"):
            raise RuntimeError("O modelo atual nao aceita destinos manuais.")
        self.mobility_model.definir_novo_destino(x, y)
        self.quantidade_novos_destinos = self.mobility_model.contador_novos_destinos

    def adicionar_destino_manual(self, x, y):
        if not hasattr(self.mobility_model, "adicionar_destino"):
            raise RuntimeError("O modelo atual nao aceita destinos manuais.")
        self.mobility_model.adicionar_destino(x, y)
        self.quantidade_novos_destinos = self.mobility_model.contador_novos_destinos

    def obter_destinos_manuais(self):
        fila = getattr(self.mobility_model, "destinos_pendentes", [])
        waypoint_atual = getattr(self.mobility_model, "waypoint_atual", None)
        destinos = []
        if waypoint_atual is not None:
            destinos.append((float(waypoint_atual[0]), float(waypoint_atual[1])))
        destinos.extend((float(x), float(y)) for x, y in fila)
        return destinos

    def coordenada_manual_valida(self, x, y):
        if not hasattr(self.mobility_model, "coordenada_valida"):
            return False
        return self.mobility_model.coordenada_valida(x, y)

    def consumir_evento_destino_alcancado(self):
        if not hasattr(self.mobility_model, "consumir_evento_destino_alcancado"):
            return False
        return self.mobility_model.consumir_evento_destino_alcancado()

    def medir(self, torres, tempo):
        # ... (mantém a lógica original de medição)
        rsrp_vizinhas = {}
        serv_rsrp = -999

        for torre in torres:
            rsrp = torre.calcular_sinal_recebido(self.posicao)
            if torre.id_torre == self.ligado_a_celula:
                serv_rsrp = rsrp
            else:
                rsrp_vizinhas[torre.id_torre] = rsrp

        return MeasurementReport(
            self.id_usuario,
            self.ligado_a_celula,
            serv_rsrp,
            rsrp_vizinhas,
            tempo,
        )

    def conectar_a(self, celula_id):
        self.ligado_a_celula = celula_id
