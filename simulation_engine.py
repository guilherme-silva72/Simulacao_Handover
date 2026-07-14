import copy
from dados import DadosHandover

class SimulationEngine:
    def __init__(self, usuarios, torres, controller, simulation_config, bbox, limite_duplas_destino=None):
        self.usuarios = usuarios if isinstance(usuarios, list) else [usuarios]
        self.torres = {t.id_torre: t for t in torres}
        self.torres_lista = tuple(self.torres.values())
        self.controller = controller
        self.simulation_config = simulation_config
        self.delta_t = simulation_config.execucao.delta_t_segundos
        self.bbox = bbox
        self.tempo = 0.0
        self.history = []
        self.debug_mode = True
        self.paused_on_event = False
        self.max_history_size = 1000
        self.bloqueios_anteriores = {ue.id_usuario: False for ue in self.usuarios}
        self.dados_handover = DadosHandover(sucessos=0, falhas_ttt=0, quedas_ttt=0, ping_pongs=0)
        self.tempo_critico_ping_pong = simulation_config.runtime.tempo_critico_ping_pong_segundos
        self.tempo_limite = simulation_config.execucao.duracao_total_segundos
        self.limite_duplas_destino = limite_duplas_destino
        self.rodada_atual = None
        self.total_rodadas = None
        self._resumo_final_impresso = False
        self.destino_manual_pendente = False
        self.exibir_progresso = False
        self.imprimir_resumo_final = True

        for ue in self.usuarios:
            if ue.ligado_a_celula is not None:
                tid = ue.ligado_a_celula
                if tid in self.torres:
                    self.torres[tid].conectar_ue(ue.id_usuario)

    def step(self, foco_id=0):
        if not self.debug_mode: self.paused_on_event = False
        if self.paused_on_event: return None

        self.tempo += self.delta_t
        modo_debug = self.debug_mode
        todos_estados = {}
        dados_foco = None
        algo_disparou_este_frame = False 
        evento_transicao_foco = None

        for ue in self.usuarios:
            ue.mover(self.delta_t)
            if ue.consumir_evento_destino_alcancado():
                self.destino_manual_pendente = True
            report_ue = ue.medir(self.torres_lista, self.tempo)
            target_id, ev_cont, ev_inst = self.controller.processar_relatorio(report_ue, self.delta_t, self.dados_handover, self)
            celula_origem = ue.ligado_a_celula

            ev_inst_filtrados = []
            if modo_debug:
                bloqueado_agora = any("Bloqueio" in ev or "Bloqueada" in ev for ev in ev_inst)
                tempo_str = f"{self.tempo:.2f}s"
                coord_str = f"({ue.posicao[0]:.0f}, {ue.posicao[1]:.0f})"
                is_foco = ue.id_usuario == foco_id

                for ev in ev_inst:
                    if "Bloqueio" in ev or "Bloqueada" in ev:
                        if not self.bloqueios_anteriores[ue.id_usuario]:
                            ev_inst_filtrados.append(f"[{tempo_str}] UE{ue.id_usuario}: {ev} em {coord_str}")
                            if is_foco: algo_disparou_este_frame = True
                    else:
                        ev_inst_filtrados.append(f"[{tempo_str}] UE{ue.id_usuario}: {ev} em {coord_str}")
                        if is_foco: algo_disparou_este_frame = True

                if ue.aguarda_destino_manual():
                    ev_inst_filtrados.append(f"[{tempo_str}] UE{ue.id_usuario}: destino manual alcancado em {coord_str}")
                    if is_foco:
                        algo_disparou_este_frame = True

                self.bloqueios_anteriores[ue.id_usuario] = bloqueado_agora

            if ev_cont is None:
                if ue.ligado_a_celula is not None:
                    self.torres[ue.ligado_a_celula].desconectar_ue(ue.id_usuario)
                    ue.ligado_a_celula = None
            elif target_id is not None and target_id != ue.ligado_a_celula:
                if ue.ligado_a_celula is None:
                    self.realizar_reconexao(ue, target_id)
                    tipo_transicao = "reconexao"
                else:
                    self.realizar_handover(ue, target_id)
                    tipo_transicao = "handover"
                if ue.id_usuario == foco_id:
                    evento_transicao_foco = {
                        "tipo": tipo_transicao,
                        "ue_id": ue.id_usuario,
                        "origem": celula_origem,
                        "destino": target_id,
                    }

            if modo_debug:
                todos_estados[ue.id_usuario] = {"posicao": ue.posicao, "servidora": ue.ligado_a_celula}
                
                if dados_foco is None:
                    dados_foco = {"ev_inst": [], "report": report_ue, "posicao": ue.posicao, "target": target_id, "ev_cont": ev_cont}
                dados_foco["ev_inst"].extend(ev_inst_filtrados)
                
                if ue.id_usuario == foco_id:
                    dados_foco.update({"report": report_ue, "posicao": ue.posicao, "target": target_id, "ev_cont": ev_cont})

        resumo = None
        if modo_debug:
            resumo = self._gerar_resumo_foco(todos_estados, dados_foco, evento_transicao_foco)
            self._save_state(foi_breakpoint=algo_disparou_este_frame)
        if self.destino_manual_pendente:
            self.paused_on_event = True
        elif algo_disparou_este_frame and modo_debug:
            self.paused_on_event = True

        if self.atingiu_criterio_parada():
            self.running = False
            if self.imprimir_resumo_final:
                self._imprimir_resumo_final()
            
        if self.exibir_progresso:
            print(self._mensagem_progresso())
        return resumo

    def _gerar_resumo_foco(self, todos_usuarios, dados_foco, evento_transicao_foco):
        pos_foco = dados_foco["posicao"]
        report = dados_foco["report"]
        rsrp_foco = dict(report.rsrp_vizinhas)
        if report.serving_cell_id is not None:
            rsrp_foco[report.serving_cell_id] = report.rsrp_serv
        rsrp_foco = {tid: {"rsrp": rsrp} for tid, rsrp in rsrp_foco.items()}
        return {
            "todos_usuarios": todos_usuarios,
            "rsrp_foco": rsrp_foco,
            "eventos_instantaneos": dados_foco["ev_inst"],
            "eventos_continuos": dados_foco["ev_cont"],
            "celula_servidora": dados_foco["report"].serving_cell_id,
            "posicao_ue": pos_foco,
            "handover": bool(evento_transicao_foco and evento_transicao_foco["tipo"] == "handover"),
            "transicao": evento_transicao_foco,
        }

    def realizar_handover(self, ue, nova_celula):
        tempo_atual = self.tempo
        
        
        # Verifica se está voltando para a célula imediatamente anterior
        if ue.ultima_celula_id == nova_celula:
            if (tempo_atual - ue.tempo_ultimo_ho) <= self.tempo_critico_ping_pong:
                self.dados_handover.ping_pongs += 1

        # Atualiza o histórico no objeto UE antes de trocar
        ue.ultima_celula_id = ue.ligado_a_celula
        ue.tempo_ultimo_ho = tempo_atual

        # Execução técnica do Handover
        if ue.ligado_a_celula is not None:
            self.torres[ue.ligado_a_celula].desconectar_ue(ue.id_usuario)
        
        ue.conectar_a(nova_celula)
        self.torres[nova_celula].conectar_ue(ue.id_usuario)
        self.dados_handover.sucessos += 1

    def realizar_reconexao(self, ue, nova_celula):
        ue.conectar_a(nova_celula)
        self.torres[nova_celula].conectar_ue(ue.id_usuario)

    def obter_total_destinos(self):
        return sum(ue.quantidade_novos_destinos for ue in self.usuarios)

    def obter_total_duplas_destino(self):
        return self.obter_total_destinos() // 2

    def definir_rodada(self, rodada_atual, total_rodadas):
        self.rodada_atual = rodada_atual
        self.total_rodadas = total_rodadas

    def atingiu_criterio_parada(self):
        if isinstance(self.limite_duplas_destino, int) and self.limite_duplas_destino > 0:
            return self.obter_total_destinos() >= (self.limite_duplas_destino * 2)
        return self.tempo >= self.tempo_limite

    def _mensagem_progresso(self):
        prefixo_rodada = ""
        if self.rodada_atual is not None and self.total_rodadas is not None:
            prefixo_rodada = f"Rodada {self.rodada_atual}/{self.total_rodadas} | "

        if isinstance(self.limite_duplas_destino, int) and self.limite_duplas_destino > 0:
            total_destinos_alvo = self.limite_duplas_destino * 2
            destinos_feitos = self.obter_total_destinos()
            destinos_faltando = max(0, total_destinos_alvo - destinos_feitos)
            return (
                f"{prefixo_rodada}Tempo: {self.tempo:.2f}s | "
                f"Destinos: {destinos_feitos} feitos, {destinos_faltando} faltando "
                f"| Duplas: {self.obter_total_duplas_destino()} / {self.limite_duplas_destino}"
            )
        return f"{prefixo_rodada}Tempo: {self.tempo:.2f}s / {self.tempo_limite} "

    def checar_limite_users(self, torre):
        return len(torre.ues_conectados) >= torre.limite_user

    def tem_usuario_aguardando_destino(self):
        return any(ue.aguarda_destino_manual() for ue in self.usuarios)

    def fornecer_destino_manual(self, ue_id, x, y):
        for ue in self.usuarios:
            if ue.id_usuario == ue_id:
                ue.adicionar_destino_manual(x, y)
                self.destino_manual_pendente = self.tem_usuario_aguardando_destino()
                return
        raise ValueError(f"UE {ue_id} nao encontrado.")

    def obter_destinos_manuais(self, ue_id):
        for ue in self.usuarios:
            if ue.id_usuario == ue_id:
                return ue.obter_destinos_manuais()
        raise ValueError(f"UE {ue_id} nao encontrado.")

    def _imprimir_resumo_final(self):
        if self._resumo_final_impresso:
            return

        self._resumo_final_impresso = True
        print(f"Sucessos: {self.dados_handover.sucessos}")
        print(f"Ping Pongs: {self.dados_handover.ping_pongs}")
        print(f"Quedas TTT: {self.dados_handover.quedas_ttt}")
        print(f"Falhas TTT: {self.dados_handover.falhas_ttt}")
        for ue in self.usuarios:
            print(
                f"UE{ue.id_usuario} recebeu {ue.quantidade_novos_destinos} "
                f"novos destinos do mobility model."
            )

    def _save_state(self, foi_breakpoint=False):
        if not self.debug_mode:
            return
        estado = {
            'tempo': self.tempo,
            'usuarios': copy.deepcopy(self.usuarios),
            'timers': copy.deepcopy(self.controller.timers),
            'estados_eventos': copy.deepcopy(self.controller.estados_eventos),
            'bloqueios_anteriores': copy.deepcopy(self.bloqueios_anteriores),
            'is_breakpoint': foi_breakpoint
        }
        self.history.append(estado)
        if len(self.history) > self.max_history_size: self.history.pop(0)

    def undo(self):
        if len(self.history) < 2: return False
        self.history.pop() 
        target_state = None
        while len(self.history) > 0:
            temp_state = self.history.pop()
            if temp_state.get('is_breakpoint', False) or len(self.history) == 0:
                target_state = temp_state
                break
        if target_state:
            self.tempo = target_state['tempo']
            self.usuarios = target_state['usuarios']
            self.controller.timers = target_state['timers']
            self.controller.estados_eventos = target_state['estados_eventos']
            self.bloqueios_anteriores = target_state['bloqueios_anteriores']
            self.paused_on_event = target_state['is_breakpoint']
            return True
        return False

    def resume_debug(self):
        self.paused_on_event = False
