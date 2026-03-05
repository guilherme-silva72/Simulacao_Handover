class HandoverController:
    def __init__(self, torres):
        self.torres = {t.id_torre: t for t in torres}
        self.ttt = {"A3": 0.48, "A5": 0.16} 
        self.timers = {}
        self.estados_eventos = {}

    def processar_relatorio(self, report, delta_t, engine):
        ue_id = report.ue_id
        serving_id = report.serving_cell_id
        serv_rsrp = report.rsrp_serv

        if ue_id not in self.estados_eventos:
            self.estados_eventos[ue_id] = {
                "A1": False, "A2": False, "A3": False, 
                "Pre-A3": False, "conectado": True,
                "TTT_A3_Ativo": False,
                "A3_Bloqueado_Persistente": False # Impede reinício do ciclo após falha
            }
            self.timers[ue_id] = {"A3": 0.0, "A5": 0.0}

        ev_cont = []
        ev_inst = []

        # 1. Lógica de Reconexão
        if serving_id is None or serv_rsrp < -105:
            if report.rsrp_vizinhas:
                vizinhas_ordenadas = sorted(report.rsrp_vizinhas.items(), key=lambda x: x[1], reverse=True)
                for tid, rsrp in vizinhas_ordenadas:
                    if rsrp > -95:
                        torre_alvo = self.torres[tid]
                        if not engine.checar_limite_users(torre_alvo):
                            if not self.estados_eventos[ue_id]["conectado"]:
                                ev_inst.append("Reconexão")
                                self.estados_eventos[ue_id]["conectado"] = True
                                self.estados_eventos[ue_id]["A3_Bloqueado_Persistente"] = False
                            return tid, ["Conectado"], ev_inst
                        else:
                            if "Tentativa_Conexao_Bloqueada" not in ev_inst:
                                ev_inst.append("Tentativa_Conexao_Bloqueada")

        # 2. Lógica de Desconexão
        if serving_id is not None and serv_rsrp < -105:
            if self.estados_eventos[ue_id]["conectado"]:
                ev_inst.append("Desconexão")
                self.estados_eventos[ue_id]["conectado"] = False
            self._reset_timers(ue_id)
            return None, None, ev_inst

        # 3. Lógica de Eventos Padrão (A2, A3)
        if serving_id is not None:
            serving_torre = self.torres[serving_id]
            adjacentes = serving_torre.torres_adjacentes
            vizinhas = {tid: rsrp for tid, rsrp in report.rsrp_vizinhas.items() if tid in adjacentes}

            # Restauração do Evento A2
            cond_a2 = serv_rsrp < serving_torre.limiar_A2
            self._check_event(ue_id, "A2", cond_a2, ev_cont, ev_inst)

            if vizinhas:
                vizinhas_ordenadas = sorted(vizinhas.items(), key=lambda x: x[1], reverse=True)
                best_id, best_rsrp = vizinhas_ordenadas[0]
                cond_a3 = best_rsrp > serv_rsrp + serving_torre.margem_A3

                # Reset da trava se a condição A3 deixar de existir
                if not cond_a3:
                    self.estados_eventos[ue_id]["A3_Bloqueado_Persistente"] = False

                # Log de Início de TTT (Gatilho de entrada único)
                if cond_a3 and not self.estados_eventos[ue_id]["TTT_A3_Ativo"] and not self.estados_eventos[ue_id]["A3_Bloqueado_Persistente"]:
                    ev_inst.append("TTT_A3_Iniciado")
                    self.estados_eventos[ue_id]["TTT_A3_Ativo"] = True
                elif not cond_a3:
                    self.estados_eventos[ue_id]["TTT_A3_Ativo"] = False

                resultado_ttt = self._handle_ttt(ue_id, "A3", cond_a3, best_id, delta_t, ev_cont, ev_inst)
                
                if resultado_ttt is not None:
                    target_id, cont, inst = resultado_ttt
                    
                    # Tenta realizar o handover para as melhores vizinhas válidas
                    for tid, rsrp in vizinhas_ordenadas:
                        if rsrp > serv_rsrp + serving_torre.margem_A3:
                            torre_alvo = self.torres[tid]
                            if not engine.checar_limite_users(torre_alvo):
                                inst.append("TTT_A3_Finalizado")
                                self.estados_eventos[ue_id]["TTT_A3_Ativo"] = False
                                self.estados_eventos[ue_id]["A3_Bloqueado_Persistente"] = False
                                return tid, cont, inst
                            else:
                                # Bloqueio: Ativa persistência para evitar log cíclico de TTT
                                if not self.estados_eventos[ue_id]["A3_Bloqueado_Persistente"]:
                                    inst.append("TTT_A3_Finalizado")
                                    inst.append(f"Bloqueio_T{tid}")
                                    self.estados_eventos[ue_id]["A3_Bloqueado_Persistente"] = True
                                    self.estados_eventos[ue_id]["TTT_A3_Ativo"] = False
                        else:
                            break

        return None, ev_cont, ev_inst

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
            if self.estados_eventos[ue_id].get(f"{nome}_Bloqueado_Persistente", False):
                return None
            cont.append(nome)
            self.timers[ue_id][nome] += dt
            if self.timers[ue_id][nome] >= self.ttt[nome]:
                self.timers[ue_id][nome] = 0.0
                return (target, cont, inst)
            return None 
        else:
            self.timers[ue_id][nome] = 0.0
            return None

    def _reset_timers(self, ue_id):
        if ue_id in self.timers:
            for k in self.timers[ue_id]: self.timers[ue_id][k] = 0.0