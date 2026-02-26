from measurement_report import MeasurementReport


class Usuario:
    def __init__(self, *, id_usuario, posicao_inicial, mobility_model):
        self.id_usuario = id_usuario
        self.mobility_model = mobility_model
        self.ligado_a_celula = None
        self.posicao = posicao_inicial

    def mover(self, delta_t):
        self.posicao = self.mobility_model.atualizar_posicao(delta_t)

    def medir(self, torres, tempo):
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
