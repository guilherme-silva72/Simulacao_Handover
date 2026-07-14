import tkinter as tk
from tkinter import ttk
from tkinter import messagebox
import math
from PIL import Image, ImageTk
from calculadora import Calculadora


class SimulationApp:
    def __init__(self, root, engine, simulation_config, gui_mode="normal"):
        self.root = root
        self.root.title("Simulador de Handover - Multi-User")

        self.engine = engine
        self.simulation_config = simulation_config
        self.gui_mode = gui_mode

        # 1. Configuração do tamanho da janela (Window Size)
        window_cfg = self.simulation_config.runtime.window_size
        self.root.geometry(f"{window_cfg[0]}x{window_cfg[1]}")

        self.delta_t = self.simulation_config.execucao.delta_t_segundos
        self.tempo_decorrido = 0.0
        self.running = False

        self.canvas_padding = 24
        self.max_canvas_size = 1100
        self._resize_job = None
        self.cores_torre = {
            0: "#1565C0",
            1: "#C62828",
        }
        self.cor_p1 = {
            "fill": "#f5b041",
            "outline": "#EF6C00",
        }
        self.cores_direcao = {
            "t1_para_t0": {
                "p2_outline": "#AD1457",
                "limiar": "#C62828",
            },
            "t0_para_t1": {
                "p2_outline": "#2E7D32",
                "limiar": "#1565C0",
            },
        }
        self.calculadora = Calculadora(
            torres=list(self.engine.torres.values()),
            velocidade_ue=self.simulation_config.usuario_principal.velocidade,
            tempo_critico_ping_pong=self.simulation_config.runtime.tempo_critico_ping_pong_segundos,
            bbox=self.engine.bbox,
            ttt_a3=self.simulation_config.runtime.ttt_padrao_segundos,
        )
        self.modo_inspecao_p2 = tk.BooleanVar(value=(self.gui_mode == "inspecao_p1_p2"))
        self.intersecao_p2_destacada = None
        
        # 2. Cálculos de escala e foco na área de sinal garantido
        self._calcular_dimensoes_e_centralizacao()

        # 3. Inicialização Completa da UI e Assets
        self.setup_ui()
        self._carregar_assets()
        self.desenhar_cenario()
        self.top_frame.bind("<Configure>", self._ao_redimensionar_janela)

    def _calcular_dimensoes_e_centralizacao(self, canvas_w=None, canvas_h=None):
        """Define a escala e o foco no retângulo de sinal útil."""
        torres = list(self.engine.torres.values())
        
        # Descobre os limites do retângulo de sinal (Universo do RWP)
        self.x_min = min(t.posicao[0] - t.obter_raio_limite_critico() for t in torres)
        self.x_max = max(t.posicao[0] + t.obter_raio_limite_critico() for t in torres)
        self.y_min = min(t.posicao[1] - t.obter_raio_limite_critico() for t in torres)
        self.y_max = max(t.posicao[1] + t.obter_raio_limite_critico() for t in torres)

        largura_util = self.x_max - self.x_min
        altura_util = self.y_max - self.y_min

        canvas_w = float(canvas_w or self.max_canvas_size)
        canvas_h = float(canvas_h or self.max_canvas_size)
        area_util_w = max(320.0, canvas_w - (2 * self.canvas_padding))
        area_util_h = max(320.0, canvas_h - (2 * self.canvas_padding))

        self.scale = min(area_util_w / largura_util, area_util_h / altura_util)

        self.canvas_w = max(400.0, canvas_w)
        self.canvas_h = max(400.0, canvas_h)

        # Centraliza o ponto médio da área de cobertura
        avg_x = (self.x_min + self.x_max) / 2
        avg_y = (self.y_min + self.y_max) / 2

        self.offset_x = (self.canvas_w / 2) - (avg_x * self.scale)
        self.offset_y = (self.canvas_h / 2) - (avg_y * self.scale)

    def to_screen(self, x, y):
        """Converte coordenadas reais para pixels, aplicando o foco e centralização."""
        screen_x = (x * self.scale) + self.offset_x
        screen_y = (y * self.scale) + self.offset_y
        return screen_x, screen_y

    def to_world(self, screen_x, screen_y):
        """Converte pixels do canvas para coordenadas reais do cenário."""
        x = (screen_x - self.offset_x) / self.scale
        y = (screen_y - self.offset_y) / self.scale
        return x, y

    def _quantizar_ponto_mundo(self, x, y):
        return float(round(x)), float(round(y))

    def setup_ui(self):
        # Container Principal
        self.main_container = ttk.Frame(self.root, padding="10")
        self.main_container.pack(fill="both", expand=True)

        # Frame Superior (Mapa + Sidebar)
        self.top_frame = ttk.Frame(self.main_container)
        self.top_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        # Canvas (Mapa)
        self.canvas = tk.Canvas(
            self.top_frame, 
            width=self.canvas_w, 
            height=self.canvas_h, 
            bg="white", 
            highlightthickness=1, 
            relief="solid"
        )
        self.canvas.pack(side=tk.LEFT, padx=5, pady=5, fill=tk.BOTH, expand=True)
        self.canvas.bind("<Button-1>", self._ao_clicar_no_mapa)

        # Sidebar Lateral Restaurada
        self.sidebar = ttk.LabelFrame(self.top_frame, text=" Controles ", padding="10")
        self.sidebar.pack(side=tk.LEFT, fill=tk.Y, padx=10, expand=False)

        self.btn_toggle = ttk.Button(self.sidebar, text="Iniciar", command=self.toggle_simulation)
        self.btn_toggle.pack(fill=tk.X, pady=5)

        self.btn_resume = ttk.Button(self.sidebar, text="Continuar", command=self.resume_from_debug, state="disabled")
        self.btn_resume.pack(fill=tk.X, pady=5)

        self.btn_undo = ttk.Button(self.sidebar, text="⬅ Retroceder Passo", command=self.undo_step)
        self.btn_undo.pack(fill=tk.X, pady=5)

        self.btn_ver_dados = ttk.Button(self.sidebar, text="Ver Dados", command=self.mostrar_dados_simulacao)
        self.btn_ver_dados.pack(fill=tk.X, pady=5)

        ttk.Separator(self.sidebar).pack(fill="x", pady=10)

        self.lbl_tempo = ttk.Label(self.sidebar, text="Tempo: 0.0s", font=("Helvetica", 10, "bold"))
        self.lbl_tempo.pack(anchor="w", pady=5)

        self.debug_var = tk.BooleanVar(value=True)
        self.chk_debug = ttk.Checkbutton(self.sidebar, text="Pausar no Evento", variable=self.debug_var, command=self.update_debug_mode)
        self.chk_debug.pack(anchor="w", pady=5)

        self.chk_inspecao_p2 = ttk.Checkbutton(
            self.sidebar,
            text="Inspecionar P2 por clique",
            variable=self.modo_inspecao_p2,
            command=self._ao_alternar_modo_inspecao_p2,
        )
        self.chk_inspecao_p2.pack(anchor="w", pady=5)

        ttk.Label(self.sidebar, text="Destino manual [x,y]:").pack(anchor="w", pady=(10, 0))
        self.entry_destino = ttk.Entry(self.sidebar)
        self.entry_destino.pack(fill=tk.X, pady=5)
        self.entry_destino.bind("<Return>", self._ao_confirmar_destino_digitado)

        self.btn_add_destino = ttk.Button(self.sidebar, text="Adicionar Destino", command=self._ao_confirmar_destino_digitado)
        self.btn_add_destino.pack(fill=tk.X, pady=5)

        ttk.Label(self.sidebar, text="Fila de destinos:").pack(anchor="w", pady=(10, 0))
        self.lista_destinos = tk.Text(self.sidebar, height=6, bg="#f4f6f7", fg="#2c3e50", font=("Consolas", 9))
        self.lista_destinos.pack(fill=tk.X, pady=5)
        self.lista_destinos.config(state="disabled")

        ttk.Label(self.sidebar, text="Níveis RSRP (Foco):").pack(anchor="w", pady=(10, 0))
        
        # Tabela RSRP Restaurada
        self.tree_frame = ttk.Frame(self.sidebar)
        self.tree_frame.pack(fill=tk.BOTH, expand=True)
        self.rsrp_table = ttk.Treeview(self.tree_frame, columns=("ID", "RSRP"), show="headings", height=8)
        self.rsrp_table.heading("ID", text="Torre")
        self.rsrp_table.heading("RSRP", text="dBm")
        self.rsrp_table.column("ID", width=50, anchor="center")
        self.rsrp_table.column("RSRP", width=70, anchor="center")
        self.rsrp_table.pack(side=tk.LEFT, fill=tk.BOTH)

        # Terminal de Logs Restaurado (Parte Inferior)
        self.log_frame = ttk.LabelFrame(self.main_container, text=" Terminal de Eventos ")
        self.log_frame.pack(side=tk.BOTTOM, fill=tk.BOTH, expand=True, pady=10)

        self.terminal = tk.Text(self.log_frame, height=8, bg="#1e1e1e", fg="#d4d4d4", font=("Consolas", 10))
        self.terminal.pack(fill=tk.BOTH, side=tk.LEFT, expand=True, padx=5, pady=5)

        scroll = ttk.Scrollbar(self.log_frame, command=self.terminal.yview)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.terminal.config(yscrollcommand=scroll.set)
        
        self.terminal.tag_config("HO", foreground="#ff4757", font=("Consolas", 10, "bold"))
        self.terminal.tag_config("DEBUG", foreground="#eccc68")

    def log(self, msg, tag="SYS"):
        self.terminal.insert(tk.END, f"> {msg}\n", tag)
        self.terminal.see(tk.END)

    def _carregar_assets(self):
        try:
            pil_ue = Image.open("user_icon.png").convert("RGBA")
            self.img_ue = ImageTk.PhotoImage(pil_ue.resize((24, 24), Image.Resampling.LANCZOS))
            pil_tower = Image.open("tower_icon.png").convert("RGBA")
            self.img_tower = ImageTk.PhotoImage(pil_tower.resize((32, 32), Image.Resampling.LANCZOS))
        except Exception as e:
            print(f"Assets não carregados: {e}")
            self.img_ue = self.img_tower = None

    def update_debug_mode(self):
        self.engine.debug_mode = self.debug_var.get()

    def _coletar_dados_simulacao(self):
        runtime = self.simulation_config.runtime
        usuario = self.simulation_config.usuario_principal
        a3_margem = self.simulation_config.torres[0].limiares_ho.a3_margem

        return {
            "cenario": self.simulation_config.nome_cenario,
            "ttt_padrao_segundos": runtime.ttt_padrao_segundos,
            "tempo_critico_ping_pong_s": runtime.tempo_critico_ping_pong_segundos,
            "limiar_critico_conexao_dBm": runtime.limiar_critico_conexao,
            "velocidade_ue_ms": usuario.velocidade,
            "a3_margem_dB": a3_margem,
            "novos_destinos_total": sum(ue.quantidade_novos_destinos for ue in self.engine.usuarios),
            "handovers_sucesso": self.engine.dados_handover.sucessos,
            "ping_pongs": self.engine.dados_handover.ping_pongs,
            "quedas_ttt": self.engine.dados_handover.quedas_ttt,
            "falhas_ttt": self.engine.dados_handover.falhas_ttt,
            "tempo_atual_s": round(self.engine.tempo, 2),
        }

    def mostrar_dados_simulacao(self):
        dados = self._coletar_dados_simulacao()

        janela = tk.Toplevel(self.root)
        janela.title("Dados da Simulacao")
        janela.geometry("420x320")

        frame = ttk.Frame(janela, padding="12")
        frame.pack(fill=tk.BOTH, expand=True)

        texto = tk.Text(frame, bg="#1e1e1e", fg="#d4d4d4", font=("Consolas", 10), wrap="word")
        texto.pack(fill=tk.BOTH, expand=True)

        linhas = [f"{chave}: {valor}" for chave, valor in dados.items()]
        texto.insert(tk.END, "\n".join(linhas))
        texto.config(state="disabled")

    def _desenhar_usuarios(self):
        for ue in self.engine.usuarios:
            ux, uy = self.to_screen(ue.posicao[0], ue.posicao[1])
            tag = f"ue_{ue.id_usuario}"
            self.canvas.delete(tag)
            if self.img_ue:
                self.canvas.create_image(ux, uy, image=self.img_ue, tags=tag)

    def _obter_ue(self, ue_id=1):
        return next((usuario for usuario in self.engine.usuarios if usuario.id_usuario == ue_id), None)

    def _formatar_destinos(self, ue_id=1):
        ue = self._obter_ue(ue_id)
        if ue is not None and ue.modelo_mobilidade == "estatico":
            x, y = ue.posicao
            return f"Posicao estatica: ({x:.2f}, {y:.2f})"

        destinos = self.engine.obter_destinos_manuais(ue_id)
        if not destinos:
            return "[]"

        linhas = []
        for i, (x, y) in enumerate(destinos):
            prefixo = "Atual" if i == 0 else f"Fila {i}"
            linhas.append(f"{prefixo}: ({x:.2f}, {y:.2f})")
        return "\n".join(linhas)

    def _atualizar_painel_destinos(self, ue_id=1):
        if not hasattr(self, "lista_destinos"):
            return
        self.lista_destinos.config(state="normal")
        self.lista_destinos.delete("1.0", tk.END)
        self.lista_destinos.insert(tk.END, self._formatar_destinos(ue_id))
        self.lista_destinos.config(state="disabled")

    def _adicionar_destino_manual(self, x, y, ue_id=1):
        ue = self._obter_ue(ue_id)
        if ue is None:
            return False

        if ue.modelo_mobilidade == "estatico":
            return self._definir_posicao_estatica(x, y, ue_id)

        if not ue.coordenada_manual_valida(x, y):
            messagebox.showerror(
                "Coordenadas invalidas",
                "O ponto informado esta fora da BoundingBox de disponibilidade do RWP.",
                parent=self.root,
            )
            return False

        self.engine.fornecer_destino_manual(ue_id, x, y)
        self.engine.resume_debug()
        self.log(f"Destino enfileirado para UE{ue_id}: ({x:.2f}, {y:.2f})", "SYS")
        self._atualizar_painel_destinos(ue_id)
        self.desenhar_cenario()
        if not self.running and not self.engine.paused_on_event:
            self.running = True
            self.btn_toggle.config(text="Pausar")
            self.btn_resume.config(state="disabled")
            self.root.after(1, self.run_loop)
        elif not self.running and self.engine.tem_usuario_aguardando_destino():
            self.running = True
            self.btn_toggle.config(text="Pausar")
            self.btn_resume.config(state="disabled")
            self.root.after(1, self.run_loop)
        return True

    def _definir_posicao_estatica(self, x, y, ue_id=1):
        ue = self._obter_ue(ue_id)
        if ue is None:
            return False

        if not ue.coordenada_manual_valida(x, y):
            messagebox.showerror(
                "Coordenadas invalidas",
                "O ponto informado esta fora da BoundingBox de disponibilidade do RWP.",
                parent=self.root,
            )
            return False

        ue.teleportar_para(x, y)
        self.log(f"Posicao estatica definida para UE{ue_id}: ({x:.2f}, {y:.2f})", "SYS")
        self._atualizar_painel_destinos(ue_id)
        self.desenhar_cenario()
        return True

    def _ao_confirmar_destino_digitado(self, event=None):
        texto = self.entry_destino.get().strip()
        if not texto:
            return

        try:
            if not (texto.startswith("[") and texto.endswith("]")):
                raise ValueError
            x_str, y_str = texto[1:-1].split(",", 1)
            x = float(x_str.strip().replace(",", "."))
            y = float(y_str.strip().replace(",", "."))
            x, y = self._quantizar_ponto_mundo(x, y)
        except ValueError:
            messagebox.showerror(
                "Formato invalido",
                "Use o formato [x,y], por exemplo [5400.00,5000.00].",
                parent=self.root,
            )
            return

        if self._adicionar_destino_manual(x, y):
            self.entry_destino.delete(0, tk.END)

    def _calcular_circulo_apolonio(self, torre_origem, torre_destino, margem_a3):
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

    def _desenhar_circulo_a3(self, torre_origem, torre_destino, cor):
        margem_a3 = min(torre_origem.margem_A3, torre_destino.margem_A3)
        circulo = self._calcular_circulo_apolonio(torre_origem, torre_destino, margem_a3)
        if circulo is None:
            return

        centro_x, centro_y, raio = circulo
        self._desenhar_descricao_geometrica(
            {
                "tipo": "circulo",
                "centro_x": centro_x,
                "centro_y": centro_y,
                "raio": raio,
            },
            cor,
            width=2,
            dash=(4, 2),
        )

    def _desenhar_contornos_a3(self):
        pares_processados = set()

        for t_id, torre in self.engine.torres.items():
            for vizinha_id in torre.torres_adjacentes:
                par = tuple(sorted((t_id, vizinha_id)))
                if vizinha_id not in self.engine.torres or par in pares_processados:
                    continue

                pares_processados.add(par)
                torre_a = self.engine.torres[par[0]]
                torre_b = self.engine.torres[par[1]]
                self._desenhar_circulo_a3(torre_a, torre_b, self.cores_direcao["t0_para_t1"]["limiar"])
                self._desenhar_circulo_a3(torre_b, torre_a, self.cores_direcao["t1_para_t0"]["limiar"])

    def _desenhar_arcos_circulo_recortados(self, descricao, cor, width=2, dash=None):
        bbox = self.engine.bbox
        y_min = float(bbox.y_min)
        y_max = float(bbox.y_max)
        altura = max(1.0, y_max - y_min)
        passos = max(120, int(self.canvas_h))
        pontos_esquerda = []
        pontos_direita = []
        centro_x = float(descricao["centro_x"])
        centro_y = float(descricao["centro_y"])
        raio = float(descricao["raio"])

        for indice in range(passos + 1):
            y = y_min + (altura * indice / passos)
            termo = (raio * raio) - ((y - centro_y) * (y - centro_y))
            if termo < 0:
                continue
            delta_x = math.sqrt(max(0.0, termo))
            x_esquerda = centro_x - delta_x
            x_direita = centro_x + delta_x
            sx_e, sy = self.to_screen(x_esquerda, y)
            sx_d, _ = self.to_screen(x_direita, y)
            pontos_esquerda.extend((sx_e, sy))
            pontos_direita.extend((sx_d, sy))

        if len(pontos_esquerda) >= 4:
            self.canvas.create_line(*pontos_esquerda, fill=cor, width=width, dash=dash, smooth=True)
        if len(pontos_direita) >= 4:
            self.canvas.create_line(*pontos_direita, fill=cor, width=width, dash=dash, smooth=True)

    def _desenhar_descricao_geometrica(self, descricao, cor, width=2, dash=None):
        if descricao["tipo"] == "linha":
            x = descricao["x"]
            y_min = self.engine.bbox.y_min
            y_max = self.engine.bbox.y_max
            x1, y1 = self.to_screen(x, y_min)
            x2, y2 = self.to_screen(x, y_max)
            self.canvas.create_line(
                x1,
                y1,
                x2,
                y2,
                fill=cor,
                width=width,
                dash=dash,
            )
            return

        self._desenhar_arcos_circulo_recortados(descricao, cor, width=width, dash=dash)

    def _desenhar_segmentos_mascarados(self, segmentos, cor):
        for x_inicio, x_fim, y in segmentos:
            x1, y1_topo = self.to_screen(x_inicio - 0.5, y - 0.5)
            x2, y2_base = self.to_screen(x_fim + 0.5, y + 0.5)
            self.canvas.create_rectangle(
                min(x1, x2),
                min(y1_topo, y2_base),
                max(x1, x2),
                max(y1_topo, y2_base),
                fill=cor,
                outline="",
            )

    def _desenhar_contorno_por_segmentos_horizontais(self, segmentos, cor, width=1):
        if not segmentos:
            return

        segmentos_ordenados = sorted(segmentos, key=lambda item: item[2])
        pontos_esquerda = []
        pontos_direita = []
        for x_inicio, x_fim, y in segmentos_ordenados:
            sx_e, sy = self.to_screen(x_inicio - 0.5, y)
            sx_d, _ = self.to_screen(x_fim + 0.5, y)
            pontos_esquerda.extend((sx_e, sy))
            pontos_direita.extend((sx_d, sy))

        if len(pontos_esquerda) >= 4:
            self.canvas.create_line(*pontos_esquerda, fill=cor, width=width, smooth=True)
        if len(pontos_direita) >= 4:
            self.canvas.create_line(*pontos_direita, fill=cor, width=width, smooth=True)

        x_inicio_topo, x_fim_topo, y_topo = segmentos_ordenados[0]
        x_inicio_base, x_fim_base, y_base = segmentos_ordenados[-1]
        x1_topo, y1_topo = self.to_screen(x_inicio_topo - 0.5, y_topo - 0.5)
        x2_topo, y2_topo = self.to_screen(x_fim_topo + 0.5, y_topo - 0.5)
        x1_base, y1_base = self.to_screen(x_inicio_base - 0.5, y_base + 0.5)
        x2_base, y2_base = self.to_screen(x_fim_base + 0.5, y_base + 0.5)
        self.canvas.create_line(x1_topo, y1_topo, x2_topo, y2_topo, fill=cor, width=width)
        self.canvas.create_line(x1_base, y1_base, x2_base, y2_base, fill=cor, width=width)

    def _desenhar_frente_interna_por_segmentos_horizontais(self, segmentos, lado, cor, width=1):
        if not segmentos:
            return

        segmentos_ordenados = sorted(segmentos, key=lambda item: item[2])
        pontos = []
        for x_inicio, x_fim, y in segmentos_ordenados:
            x_borda = x_fim + 0.5 if lado == "direita" else x_inicio - 0.5
            sx, sy = self.to_screen(x_borda, y)
            pontos.extend((sx, sy))

        if len(pontos) >= 4:
            self.canvas.create_line(*pontos, fill=cor, width=width, smooth=True)

    def _desenhar_contorno_dilatacao_retorno(self):
        segmentos_por_direcao = self.calculadora.obter_segmentos_dilatacao_retorno_por_direcao()
        segmentos_t0_t1 = segmentos_por_direcao.get("t0_para_t1", ())
        segmentos_t1_t0 = segmentos_por_direcao.get("t1_para_t0", ())
        self._desenhar_frente_interna_por_segmentos_horizontais(
            segmentos_t0_t1,
            lado="direita",
            cor="#7DCEA0",
            width=1,
        )
        self._desenhar_frente_interna_por_segmentos_horizontais(
            segmentos_t1_t0,
            lado="esquerda",
            cor="#F5B7B1",
            width=1,
        )

    def _desenhar_faixas_p1_exatas(self):
        segmentos = self.calculadora.obter_segmentos_p1_2d()
        self._desenhar_segmentos_mascarados(segmentos, self.cor_p1["outline"])

    def _desenhar_curvas_offset_p2(self):
        descricoes_por_direcao = self.calculadora.obter_descricoes_intuitivas_p2_2d_por_direcao()
        for direcao, descricao in descricoes_por_direcao.items():
            cores = self.cores_direcao[direcao]
            self._desenhar_descricao_geometrica(
                descricao,
                cores["p2_outline"],
                width=2,
                dash=None,
            )

    def _desenhar_p2_destacado(self):
        if not self.intersecao_p2_destacada:
            return
        circulo = self.intersecao_p2_destacada["circulo"]
        sx, sy = self.to_screen(circulo["centro_x"], circulo["centro_y"])
        raio_px = circulo["raio"] * self.scale
        self.canvas.create_oval(
            sx - raio_px,
            sy - raio_px,
            sx + raio_px,
            sy + raio_px,
            outline="#424242",
            width=2,
            dash=(6, 4),
        )
        segmentos = self.intersecao_p2_destacada["segmentos_intersecao"]
        self._desenhar_segmentos_mascarados(segmentos, "#2ECC71")

    def _desenhar_circulos_acao_ue_media(self):
        circulos = self.calculadora.obter_circulos_acao_ue_media_por_direcao()
        for circulo in circulos.values():
            sx, sy = self.to_screen(circulo["centro_x"], circulo["centro_y"])
            raio_px = circulo["raio"] * self.scale
            self.canvas.create_oval(
                sx - raio_px,
                sy - raio_px,
                sx + raio_px,
                sy + raio_px,
                outline="#424242",
                width=2,
                dash=(6, 4),
            )

    def desenhar_cenario(self):
        self.canvas.delete("all")

        # Desenho da BoundingBox real (intersecção geométrica dos círculos)
        bbox = self.engine.bbox
        x_min_s, y_min_s = self.to_screen(bbox.x_min, bbox.y_min)
        x_max_s, y_max_s = self.to_screen(bbox.x_max, bbox.y_max)
        self.canvas.create_rectangle(x_min_s, y_min_s, x_max_s, y_max_s, outline="#000000", width=2)

        self._desenhar_contorno_dilatacao_retorno()

        for t_id, t in self.engine.torres.items():
            sx, sy = self.to_screen(t.posicao[0], t.posicao[1])
            cor_torre = self.cores_torre.get(t.id_torre, "#2c3e50")
            try:
                r_crit = t.obter_raio_limite_critico() * self.scale
                self.canvas.create_oval(sx-r_crit, sy-r_crit, sx+r_crit, sy+r_crit, outline="#000000", width=2)
            except: pass
            self.canvas.create_oval(
                sx - 18,
                sy - 18,
                sx + 18,
                sy + 18,
                outline=cor_torre,
                width=2,
            )
            if self.img_tower: self.canvas.create_image(sx, sy, image=self.img_tower)
            self.canvas.create_text(sx, sy+25, text=f"T{t.id_torre}", font=("Arial", 8, "bold"), fill=cor_torre)

        self._desenhar_contornos_a3()
        self._desenhar_faixas_p1_exatas()
        self._desenhar_p2_destacado()
        self._desenhar_usuarios()
        self._atualizar_painel_destinos()

    def update_gui(self, report):
        if report is None: return
        self.lbl_tempo.config(text=f"Tempo: {self.engine.tempo:.1f}s")
        self.desenhar_cenario()
        
        if report["eventos_instantaneos"]:
            for ev in report["eventos_instantaneos"]: self.log(ev, "DEBUG")
            transicao = report.get("transicao")
            if transicao:
                x, y = report["posicao_ue"]
                ue_id = transicao["ue_id"]
                origem = transicao["origem"]
                destino = transicao["destino"]
                if transicao["tipo"] == "handover":
                    self.log(
                        f"[{self.engine.tempo:.2f}s] HO UE{ue_id}: T{origem} -> T{destino} em ({x:.0f}, {y:.0f})",
                        "HO",
                    )
                elif transicao["tipo"] == "reconexao":
                    self.log(
                        f"[{self.engine.tempo:.2f}s] Reconexao UE{ue_id} -> T{destino} em ({x:.0f}, {y:.0f})",
                        "HO",
                    )

        for i in self.rsrp_table.get_children(): self.rsrp_table.delete(i)
        sorted_rsrp = sorted(report["rsrp_foco"].items(), key=lambda x: x[1]['rsrp'], reverse=True)
        for tid, d in sorted_rsrp:
            self.rsrp_table.insert("", "end", values=(f"T{tid}", f"{d['rsrp']:.1f}"))

    def toggle_simulation(self):
        self.running = not self.running
        self.btn_toggle.config(text="Pausar" if self.running else "Retomar")
        if self.running:
            if self.engine.tem_usuario_aguardando_destino():
                self.log("Adicione destinos pelo mapa ou pelo campo [x,y].", "SYS")
                self.desenhar_cenario()
                self.running = False
                self.btn_toggle.config(text="Retomar")
                return
            self.btn_resume.config(state="disabled")
            self.run_loop()

    def resume_from_debug(self):
        self.engine.resume_debug()
        self.btn_resume.config(state="disabled")
        self.toggle_simulation()

    def undo_step(self):
        if self.engine.undo():
            self.log("Retrocedendo estado...", "DEBUG")
            self.desenhar_cenario()
            self.lbl_tempo.config(text=f"Tempo: {self.engine.tempo:.1f}s")

    def run_loop(self):
        if not self.running: return
        if self.engine.paused_on_event:
            if self.engine.tem_usuario_aguardando_destino():
                self.running = False
                self.btn_toggle.config(text="Retomar")
                self.btn_resume.config(state="disabled")
                self.log("Fila esgotada. Adicione novos destinos pelo mapa ou pelo campo [x,y].", "SYS")
                self.desenhar_cenario()
                return
            self.running = False
            self.btn_toggle.config(text="Retomar")
            self.btn_resume.config(state="normal")
            return

        report = self.engine.step(foco_id=1)
        self.update_gui(report)
        
        if self.engine.atingiu_criterio_parada():
            self.running = False
            self.log("Fim da simulação.", "SYS")
            return
        self.root.after(1, self.run_loop)

    def _ao_clicar_no_mapa(self, event):
        if self.modo_inspecao_p2.get():
            x, y = self.to_world(event.x, event.y)
            x, y = self._quantizar_ponto_mundo(x, y)
            ue = self._obter_ue()
            if ue is None:
                return
            if not ue.coordenada_manual_valida(x, y):
                return
            ue.teleportar_para(x, y)
            self.intersecao_p2_destacada = self.calculadora.obter_intersecao_p2_para_ponto_p1((x, y))
            self.desenhar_cenario()
            return
        ue = self._obter_ue()
        if ue is None or not hasattr(ue.mobility_model, "adicionar_destino"):
            if ue is not None and ue.modelo_mobilidade == "estatico":
                x, y = self.to_world(event.x, event.y)
                x, y = self._quantizar_ponto_mundo(x, y)
                self._definir_posicao_estatica(x, y, ue.id_usuario)
            return
        self.solicitar_destino_manual_gui(event)

    def _ao_alternar_modo_inspecao_p2(self):
        if not self.modo_inspecao_p2.get():
            self.intersecao_p2_destacada = None
        self.desenhar_cenario()

    def _ao_redimensionar_janela(self, event):
        if event.widget is not self.top_frame:
            return
        if self._resize_job is not None:
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after(50, self._aplicar_redimensionamento_canvas)

    def _aplicar_redimensionamento_canvas(self):
        self._resize_job = None
        largura_sidebar = self.sidebar.winfo_width() or self.sidebar.winfo_reqwidth()
        largura_disponivel = max(520, self.top_frame.winfo_width() - largura_sidebar - 30)
        altura_disponivel = max(520, self.top_frame.winfo_height() - 10)
        self._calcular_dimensoes_e_centralizacao(largura_disponivel, altura_disponivel)
        self.canvas.config(width=int(self.canvas_w), height=int(self.canvas_h))
        self.desenhar_cenario()

    def solicitar_destino_manual_gui(self, event, ue_id=1):
        x, y = self.to_world(event.x, event.y)
        x, y = self._quantizar_ponto_mundo(x, y)
        return self._adicionar_destino_manual(x, y, ue_id)
