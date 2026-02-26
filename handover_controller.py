import time


class HandoverController:

    def __init__(self, torres):

        self.torres = {t.id_torre: t for t in torres}

        self.ttt = {
            "A3": 1000000000,
            "A5": 0.5
        }

        
        self.timers = {}

        self.estados_eventos = {}

        self.ttt_true = False


    def processar_relatorio(self, report, delta_t):

        ue_id = report.ue_id
        serving_id = report.serving_cell_id

        if serving_id not in self.torres:
            return None, [], []

        serving_torre = self.torres[serving_id]


        # inicialização de estruturas
        if ue_id not in self.timers:

            self.timers[ue_id] = {
                "A3": 0.0,
                "A5": 0.0
            }

            self.estados_eventos[ue_id] = {
                "A1": False,
                "A2": False,
                "A4": False,
                "A3": False,
                "A5": False
            }


        eventos_continuos = []
        eventos_instantaneos = []


        serv_rsrp = report.rsrp_serv


        # ---------------- FILTRO ADJACÊNCIA ----------------

        adjacentes = serving_torre.torres_adjacentes

        vizinhas_validas = {

            tid: rsrp
            for tid, rsrp in report.rsrp_vizinhas.items()
            if tid in adjacentes

        }

        if not vizinhas_validas:

            self._reset_timers(ue_id)

            return None, eventos_continuos, eventos_instantaneos


        best_id = max(vizinhas_validas, key=vizinhas_validas.get)

        best_rsrp = vizinhas_validas[best_id]


        # ---------------- A1 ----------------

        estado = serv_rsrp > serving_torre.limiar_A1

        if estado:

            eventos_continuos.append("A1")

        self.estados_eventos[ue_id]["A1"] = estado


        # ---------------- A2 ----------------

        estado = serv_rsrp < serving_torre.limiar_A2

        if estado:

            eventos_continuos.append("A2")

        self.estados_eventos[ue_id]["A2"] = estado


        # ---------------- A4 ----------------

        estado = best_rsrp > serving_torre.limiar_A4

        if estado:

            eventos_continuos.append("A4")

        self.estados_eventos[ue_id]["A4"] = estado


        # ---------------- A3 ----------------

        condicao_A3 = best_rsrp > serv_rsrp + serving_torre.margem_A3


        if condicao_A3:

            eventos_continuos.append("A3")

            if not self.estados_eventos[ue_id]["A3"]:

                eventos_instantaneos.append("A3")

            self.estados_eventos[ue_id]["A3"] = True


            self.timers[ue_id]["A3"] += delta_t


            if self.timers[ue_id]["A3"] >= self.ttt["A3"]:

                print(f"TTT A3 atingido para UE{ue_id} → T{best_id}")
                print(self.timers[ue_id]["A3"])

                time.sleep(15)  # simula processamento

                self.timers[ue_id]["A3"] = 0.0

            
                return best_id, eventos_continuos, eventos_instantaneos


        else:

            self.estados_eventos[ue_id]["A3"] = False

            self.timers[ue_id]["A3"] = 0.0


        # ---------------- A5 ----------------

        condicao_A5 = (

            serv_rsrp < serving_torre.limiar_A5_1 and

            best_rsrp > serving_torre.limiar_A5_2

        )


        if condicao_A5:

            eventos_continuos.append("A5")

            if not self.estados_eventos[ue_id]["A5"]:

                eventos_instantaneos.append("A5")

            self.estados_eventos[ue_id]["A5"] = True


            self.timers[ue_id]["A5"] += delta_t


            if self.timers[ue_id]["A5"] >= self.ttt["A5"]:

                self.timers[ue_id]["A5"] = 0.0

                return best_id, eventos_continuos, eventos_instantaneos


        else:

            self.estados_eventos[ue_id]["A5"] = False

            self.timers[ue_id]["A5"] = 0.0


        return None, eventos_continuos, eventos_instantaneos



    def _reset_timers(self, ue_id):

        self.timers[ue_id]["A3"] = 0.0

        self.timers[ue_id]["A5"] = 0.0