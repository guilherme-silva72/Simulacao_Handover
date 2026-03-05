from measurement_report import MeasurementReport
from mobility_model import StraightLineModel # Importe os modelos necessários

class Usuario:
    def __init__(self, *, id_usuario, posicao_inicial, trajetoria, velocidade=5.0):
        self.id_usuario = id_usuario
        self.posicao = posicao_inicial
        self.trajetoria = trajetoria  # Agora a trajetória vive aqui
        self.velocidade = velocidade
        
        # O usuário gerencia seu próprio modelo
        self.mobility_model = StraightLineModel(
            posicao_inicial=posicao_inicial,
            velocidade=self.velocidade,
            waypoints=self.trajetoria
        )
        
        self.ligado_a_celula = None

    def mover(self, delta_t):
        self.posicao = self.mobility_model.atualizar_posicao(delta_t)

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