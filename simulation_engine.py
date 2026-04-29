import copy
from dados import DadosHandover
import json

class SimulationEngine:
    def __init__(self, usuarios, torres, controller, delta_t, bbox):
        self.usuarios = usuarios if isinstance(usuarios, list) else [usuarios]
        self.torres = {t.id_torre: t for t in torres}
        self.controller = controller
        self.delta_t = delta_t
        self.bbox = bbox
        self.tempo = 0.0
        self.history = []
        self.debug_mode = True
        self.paused_on_event = False
        self.max_history_size = 1000
        self.bloqueios_anteriores = {ue.id_usuario: False for ue in self.usuarios}
        self.dados_handover = DadosHandover(sucessos=0, falhas_ttt=0, quedas_ttt=0, ping_pongs=0)
        self.tempo_critico_ping_pong = None
        self.load_config("config.json")

        for ue in self.usuarios:
            if ue.ligado_a_celula is not None:
                tid = ue.ligado_a_celula
                if tid in self.torres:
                    self.torres[tid].conectar_ue(ue.id_usuario)
    
    def load_config(self, config_path):
        with open(config_path) as f:
            config = json.load(f)
        
        self.tempo_critico_ping_pong = config["config_geral_torres"]["tempo_critico_ping_pong_segundos"]
        self.tempo_limite = config["simulacao_execucao"]["DURACAO_TOTAL_SEGUNDOS"]

    def step(self, foco_id=0):
        if not self.debug_mode: self.paused_on_event = False
        if self.paused_on_event: return None

        self.tempo += self.delta_t
        todos_estados = {}
        dados_foco = None
        algo_disparou_este_frame = False 

        for ue in self.usuarios:
            ue.mover(self.delta_t)
            report_ue = ue.medir(list(self.torres.values()), self.tempo)
            target_id, ev_cont, ev_inst = self.controller.processar_relatorio(report_ue, self.delta_t, self.dados_handover, self)

            # Filtro de eventos com adição de COORDENADAS
            ev_inst_filtrados = []
            bloqueado_agora = any("Bloqueio" in ev or "Bloqueada" in ev for ev in ev_inst)
            
            # Formata coordenadas (x, y) para o log
            coord_str = f"({ue.posicao[0]:.0f}, {ue.posicao[1]:.0f})"

            for ev in ev_inst:
                is_foco = (ue.id_usuario == foco_id)
                if "Bloqueio" in ev or "Bloqueada" in ev:
                    if not self.bloqueios_anteriores[ue.id_usuario]:
                        # Adiciona o local ao log de bloqueio
                        ev_inst_filtrados.append(f"UE{ue.id_usuario}: {ev} em {coord_str}")
                        if is_foco: algo_disparou_este_frame = True
                else:
                    # Adiciona o local a todos os outros eventos (TTT, A2, Reconexão)
                    ev_inst_filtrados.append(f"UE{ue.id_usuario}: {ev} em {coord_str}")
                    if is_foco: algo_disparou_este_frame = True

            self.bloqueios_anteriores[ue.id_usuario] = bloqueado_agora

            if ev_cont is None:
                if ue.ligado_a_celula is not None:
                    self.torres[ue.ligado_a_celula].desconectar_ue(ue.id_usuario)
                    ue.ligado_a_celula = None
            elif target_id is not None and target_id != ue.ligado_a_celula:
                self.realizar_handover(ue, target_id)

            todos_estados[ue.id_usuario] = {"posicao": ue.posicao, "servidora": ue.ligado_a_celula}
            
            if dados_foco is None:
                dados_foco = {"ev_inst": [], "report": report_ue, "posicao": ue.posicao, "target": target_id, "ev_cont": ev_cont}
            dados_foco["ev_inst"].extend(ev_inst_filtrados)
            
            if ue.id_usuario == foco_id:
                dados_foco.update({"report": report_ue, "posicao": ue.posicao, "target": target_id, "ev_cont": ev_cont})

        resumo = self._gerar_resumo_foco(todos_estados, dados_foco)
        self._save_state(foi_breakpoint=algo_disparou_este_frame)
        if algo_disparou_este_frame and self.debug_mode:
            self.paused_on_event = True

        if self.tempo >= self.tempo_limite-10:  # Limite de tempo para evitar loops infinitos
        
            self.running = False
            print(f"Sucessos: {self.dados_handover.sucessos}")
            print(f"Ping Pongs: {self.dados_handover.ping_pongs}")
            print(f"Quedas TTT: {self.dados_handover.quedas_ttt}")
            proporcao = self.dados_handover.sucessos /  self.dados_handover.quedas_ttt
            print(f"proporção sucesso/falha: {proporcao}")
        
        print(f"Tempo: {self.tempo:.2f}s / {self.tempo_limite} ")
        return resumo

    def _gerar_resumo_foco(self, todos_usuarios, dados_foco):
        pos_foco = dados_foco["posicao"]
        rsrp_foco = {t.id_torre: {"rsrp": t.calcular_sinal_recebido(pos_foco)} for t in self.torres.values()}
        return {
            "todos_usuarios": todos_usuarios,
            "rsrp_foco": rsrp_foco,
            "eventos_instantaneos": dados_foco["ev_inst"],
            "eventos_continuos": dados_foco["ev_cont"],
            "celula_servidora": dados_foco["report"].serving_cell_id,
            "posicao_ue": pos_foco,
            "handover": (dados_foco["target"] is not None)
        }

    def realizar_handover(self, ue, nova_celula):
        tempo_atual = self.tempo
        
        
        # Verifica se está voltando para a célula imediatamente anterior
        if ue.ultima_celula_id == nova_celula:

            print("condicional funcionando")
            if (tempo_atual - ue.tempo_ultimo_ho) <= self.tempo_critico_ping_pong:
                print("ping_pong detecatado")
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

    def checar_limite_users(self, torre):
        return len(torre.ues_conectados) >= torre.limite_user

    def _save_state(self, foi_breakpoint=False):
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