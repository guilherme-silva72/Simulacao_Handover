import json

class HandoverController:

    def __init__(self, torres):

        self.torres = {t.id_torre: t for t in torres}

        self.ttt = {
            "A3": 0.0,
            "A5": 0.16
        }

        self.timers = {}
        self.estados_eventos = {}

        # Limiares agora inicializados via config
        self.LIMIAR_CRITICO = -110.0
        self.LIMIAR_RECONEXAO = -100.0
        self.A5_SERV_THRESHOLD = -100.0
        self.A5_NEIGH_THRESHOLD = -90.0
        
        self.load_config("config.json")
    
    def load_config(self, config_path):
        with open(config_path) as f:
            config = json.load(f)
        
        conf_geral = config["config_geral_torres"]
        self.ttt["A3"] = conf_geral["ttt_padrao_segundos"]
        self.tempo_critico_ping_pong = conf_geral["tempo_critico_ping_pong_segundos"]
        
        # Sincronização dos novos limiares globais
        self.LIMIAR_CRITICO = conf_geral.get("limiar_critico_conexao", -110.0)
        self.LIMIAR_RECONEXAO = self.LIMIAR_CRITICO
        # Opcional: ajustar A5 para seguir o crítico se desejar
        self.A5_SERV_THRESHOLD = self.LIMIAR_RECONEXAO 

    def processar_relatorio(self, report, delta_t, dados_handover, engine):

        ue_id = report.ue_id
        serving_id = report.serving_cell_id
        serv_rsrp = report.rsrp_serv

        self._init_ue(ue_id)

        ev_cont = []
        ev_inst = []

        resultado = self._processar_reconexao(report, engine, ev_inst)
        if resultado:
            return resultado

        resultado = self._processar_desconexao(report, ue_id, serv_rsrp, ev_inst, dados_handover)
        if resultado:
            return resultado

        if serving_id is None:
            return None, ev_cont, ev_inst

        serving_torre = self.torres[serving_id]

        vizinhas = self._filtrar_vizinhas(report, serving_torre)

        self._processar_eventos_basicos(
            ue_id,
            serv_rsrp,
            serving_torre,
            vizinhas,
            ev_cont,
            ev_inst
        )

        resultado = self._processar_evento_A3(
            ue_id,
            serv_rsrp,
            serving_torre,
            vizinhas,
            delta_t,
            engine,
            ev_cont,
            ev_inst,
            dados_handover
        )

        if resultado:
            return resultado

        resultado = self._processar_evento_A5(
            ue_id,
            serv_rsrp,
            vizinhas,
            delta_t,
            engine,
            ev_cont,
            ev_inst
        )

        if resultado:
            return resultado

        return None, ev_cont, ev_inst


    def _init_ue(self, ue_id):

        if ue_id not in self.estados_eventos:

            self.estados_eventos[ue_id] = {
                "A1": False,
                "A2": False,
                "A3": False,
                "A4": False,
                "A5": False,
                "conectado": True,
                "TTT_A3_Ativo": False,
                "A3_Bloqueado_Persistente": False
            }

            self.timers[ue_id] = {
                "A3": 0.0,
                "A5": 0.0
            }


    def _processar_reconexao(self, report, engine, ev_inst):
        ue_id = report.ue_id
        serving_id = report.serving_cell_id
        serv_rsrp = report.rsrp_serv

        # MUDANÇA CRUCIAL: Só tenta reconectar se estiver DESCONECTADO (None)
        # Isso impede que o UE mude de torre via 'reconexão' enquanto ainda tem sinal da servidora,
        # forçando-o a esperar o TTT do Handover ou a queda real (RLF).
        if serving_id is None: 
            if report.rsrp_vizinhas:
                vizinhas_ordenadas = sorted(
                    report.rsrp_vizinhas.items(),
                    key=lambda x: x[1],
                    reverse=True
                )

                for tid, rsrp in vizinhas_ordenadas:
                    # Usa o mesmo limite crítico para permitir a volta do sinal
                    if rsrp > self.LIMIAR_RECONEXAO:
                        torre_alvo = self.torres[tid]
                        if not engine.checar_limite_users(torre_alvo):
                            if not self.estados_eventos[ue_id]["conectado"]:
                                ev_inst.append("Reconexão")
                                self.estados_eventos[ue_id]["conectado"] = True
                            return tid, ["Conectado"], ev_inst
        return None


    def _processar_desconexao(self, report, ue_id, serv_rsrp, ev_inst, dados_handover):
        serving_id = report.serving_cell_id

        # MUDANÇA CHAVE: Agora usa LIMIAR_CRITICO (-110) para evitar o bug de HO cancelado
        if serving_id is not None and serv_rsrp < self.LIMIAR_CRITICO:
            if self.estados_eventos[ue_id]["conectado"]:
                ev_inst.append("Radio Link Failure (RLF)")
                self.estados_eventos[ue_id]["conectado"] = False

                if self.estados_eventos[ue_id]["TTT_A3_Ativo"] and self.ttt["A3"] > 0.0:
                    self.estados_eventos[ue_id]["TTT_A3_Ativo"] = False
                    dados_handover.quedas_ttt += 1 

            self._reset_timers(ue_id)
            return None, None, ev_inst
        return None

    def _filtrar_vizinhas(self, report, serving_torre):

        adjacentes = serving_torre.torres_adjacentes

        return {
            tid: rsrp
            for tid, rsrp in report.rsrp_vizinhas.items()
            if tid in adjacentes
        }


    def _processar_eventos_basicos(
        self,
        ue_id,
        serv_rsrp,
        serving_torre,
        vizinhas,
        ev_cont,
        ev_inst
    ):

        cond_a1 = serv_rsrp > serving_torre.limiar_A1
        self._check_event(ue_id, "A1", cond_a1, ev_cont, ev_inst)

        cond_a2 = serv_rsrp < serving_torre.limiar_A2
        self._check_event(ue_id, "A2", cond_a2, ev_cont, ev_inst)


    def _processar_evento_A3(
        self,
        ue_id,
        serv_rsrp,
        serving_torre,
        vizinhas,
        delta_t,
        engine,
        ev_cont,
        ev_inst,
        dados_handover
    ):

        if not vizinhas:
            return None

        vizinhas_ordenadas = sorted(
            vizinhas.items(),
            key=lambda x: x[1],
            reverse=True
        )

        best_id, best_rsrp = vizinhas_ordenadas[0]

        cond_a3 = (
            self.estados_eventos[ue_id]["A2"]
            and best_rsrp > serv_rsrp + serving_torre.margem_A3
        )

        if not cond_a3:
            self.estados_eventos[ue_id]["A3_Bloqueado_Persistente"] = False

        if cond_a3 and not self.estados_eventos[ue_id]["TTT_A3_Ativo"]:
            if self.ttt["A3"] > 0.0:
                ev_inst.append("TTT_A3_Iniciado")
                self.estados_eventos[ue_id]["TTT_A3_Ativo"] = True

        elif not cond_a3:
            if self.estados_eventos[ue_id]["TTT_A3_Ativo"] and self.ttt["A3"] > 0.0:
                dados_handover.falhas_ttt += 1
            self.estados_eventos[ue_id]["TTT_A3_Ativo"] = False

        resultado = self._handle_ttt(
            ue_id,
            "A3",
            cond_a3,
            best_id,
            delta_t,
            ev_cont,
            ev_inst
        )

        if resultado:

            for tid, rsrp in vizinhas_ordenadas:

                if rsrp > serv_rsrp + serving_torre.margem_A3:

                    torre_alvo = self.torres[tid]

                    if not engine.checar_limite_users(torre_alvo):

                        ev_inst.append("TTT_A3_Finalizado")
                        self.estados_eventos[ue_id]["TTT_A3_Ativo"] = False
                        self.estados_eventos[ue_id]["A3_Bloqueado_Persistente"] = False

                        return tid, ev_cont, ev_inst

                    else:

                        if not self.estados_eventos[ue_id]["A3_Bloqueado_Persistente"]:
                            ev_inst.append("Bloqueio_T{}".format(tid))
                            self.estados_eventos[ue_id]["A3_Bloqueado_Persistente"] = True
                            self.estados_eventos[ue_id]["TTT_A3_Ativo"] = False

        return None


    def _processar_evento_A5(
        self,
        ue_id,
        serv_rsrp,
        vizinhas,
        delta_t,
        engine,
        ev_cont,
        ev_inst
    ):

        if not vizinhas:
            return None

        vizinhas_ordenadas = sorted(
            vizinhas.items(),
            key=lambda x: x[1],
            reverse=True
        )

        best_id, best_rsrp = vizinhas_ordenadas[0]

        cond_a5 = (
            serv_rsrp < self.A5_SERV_THRESHOLD
            and best_rsrp > self.A5_NEIGH_THRESHOLD
        )

        resultado = self._handle_ttt(
            ue_id,
            "A5",
            cond_a5,
            best_id,
            delta_t,
            ev_cont,
            ev_inst
        )

        if resultado:

            torre_alvo = self.torres[best_id]

            if not engine.checar_limite_users(torre_alvo):

                ev_inst.append("HO_A5")

                return best_id, ev_cont, ev_inst

        return None


    def _check_event(self, ue_id, nome, cond, cont, inst):

        if cond:

            cont.append(nome)

            if not self.estados_eventos[ue_id].get(nome, False):

                inst.append(nome)
                self.estados_eventos[ue_id][nome] = True

        else:

            self.estados_eventos[ue_id][nome] = False


    def _handle_ttt(self, ue_id, nome, cond, target, dt, cont, inst):

        if cond:

            cont.append(nome)

            self.timers[ue_id][nome] += dt

            if self.timers[ue_id][nome] >= self.ttt[nome]:

                self.timers[ue_id][nome] = 0.0

                return target

            return None

        else:

            self.timers[ue_id][nome] = 0.0
            return None


    def _reset_timers(self, ue_id):

        if ue_id in self.timers:

            for k in self.timers[ue_id]:

                self.timers[ue_id][k] = 0.0