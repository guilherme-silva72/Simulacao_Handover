import tkinter as tk
from tkinter import ttk
import os
from PIL import Image, ImageTk
import json
from dados import DadosHandover

class SimulationApp:
    def __init__(self, root, engine, config):
        self.root = root
        self.root.title("Simulador de Handover - Multi-User")

        self.engine = engine
        self.config = config

        # 1. Configuração do tamanho da janela (Window Size)
        window_cfg = self.config["config_geral_torres"].get("window_size", [1200, 800])
        self.root.geometry(f"{window_cfg[0]}x{window_cfg[1]}")

        self.delta_t = config['simulacao_execucao']['DELTA_T_SEGUNDOS']
        self.tempo_decorrido = 0.0
        self.running = False

        self.max_canvas_size = 700 
        
        # 2. Cálculos de escala e foco na área de sinal garantido
        self._calcular_dimensoes_e_centralizacao()

        self.dados_handover = DadosHandover(sucessos=0, falhas_ttt=0, quedas_ttt=0, ping_pongs=0)

        # 3. Inicialização Completa da UI e Assets
        self.setup_ui()
        self._carregar_assets()
        self.desenhar_cenario()
        self.load_config("config.json")

    def _calcular_dimensoes_e_centralizacao(self):
        """Define a escala e o foco no retângulo de sinal útil."""
        torres = list(self.engine.torres.values())
        
        # Descobre os limites do retângulo de sinal (Universo do RWP)
        self.x_min = min(t.posicao[0] - t.obter_raio_limite_critico() for t in torres)
        self.x_max = max(t.posicao[0] + t.obter_raio_limite_critico() for t in torres)
        self.y_min = min(t.posicao[1] - t.obter_raio_limite_critico() for t in torres)
        self.y_max = max(t.posicao[1] + t.obter_raio_limite_critico() for t in torres)

        largura_util = self.x_max - self.x_min
        altura_util = self.y_max - self.y_min

        # Ajusta escala para caber a área útil no canvas de 700px
        self.scale = min(self.max_canvas_size / largura_util, self.max_canvas_size / altura_util)
        
        self.canvas_w = largura_util * self.scale
        self.canvas_h = altura_util * self.scale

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
        self.canvas.pack(side=tk.LEFT, padx=5, pady=5)

        # Sidebar Lateral Restaurada
        self.sidebar = ttk.LabelFrame(self.top_frame, text=" Controles ", padding="10")
        self.sidebar.pack(side=tk.LEFT, fill=tk.Y, padx=10, expand=False)

        self.btn_toggle = ttk.Button(self.sidebar, text="Iniciar", command=self.toggle_simulation)
        self.btn_toggle.pack(fill=tk.X, pady=5)

        self.btn_resume = ttk.Button(self.sidebar, text="Continuar", command=self.resume_from_debug, state="disabled")
        self.btn_resume.pack(fill=tk.X, pady=5)

        self.btn_undo = ttk.Button(self.sidebar, text="⬅ Retroceder Passo", command=self.undo_step)
        self.btn_undo.pack(fill=tk.X, pady=5)

        ttk.Separator(self.sidebar).pack(fill="x", pady=10)

        self.lbl_tempo = ttk.Label(self.sidebar, text="Tempo: 0.0s", font=("Helvetica", 10, "bold"))
        self.lbl_tempo.pack(anchor="w", pady=5)

        self.debug_var = tk.BooleanVar(value=True)
        self.chk_debug = ttk.Checkbutton(self.sidebar, text="Pausar no Evento", variable=self.debug_var, command=self.update_debug_mode)
        self.chk_debug.pack(anchor="w", pady=5)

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

    def desenhar_cenario(self):
        self.canvas.delete("all")

        # Desenho da BoundingBox real (intersecção geométrica dos círculos)
        bbox = self.engine.bbox
        x_min_s, y_min_s = self.to_screen(bbox.x_min, bbox.y_min)
        x_max_s, y_max_s = self.to_screen(bbox.x_max, bbox.y_max)
        self.canvas.create_rectangle(x_min_s, y_min_s, x_max_s, y_max_s, outline="#3498db", width=2, dash=(6, 4))
        self.canvas.create_text(x_min_s + 5, y_min_s + 5, text="Limite de Cobertura RWP", fill="#3498db", anchor="nw", font=("Arial", 8))

        for t_id, t in self.engine.torres.items():
            sx, sy = self.to_screen(t.posicao[0], t.posicao[1])
            try:
                r_alc = t.obter_raio_alcance() * self.scale
                self.canvas.create_oval(sx-r_alc, sy-r_alc, sx+r_alc, sy+r_alc, outline="#91ff00", dash=(4,4))
                r_crit = t.obter_raio_limite_critico() * self.scale
                self.canvas.create_oval(sx-r_crit, sy-r_crit, sx+r_crit, sy+r_crit, outline="#ff4757", width=2)
            except: pass
            
            if self.img_tower: self.canvas.create_image(sx, sy, image=self.img_tower)
            self.canvas.create_text(sx, sy+25, text=f"T{t.id_torre}", font=("Arial", 8, "bold"))

    def update_gui(self, report):
        if report is None: return
        self.lbl_tempo.config(text=f"Tempo: {self.engine.tempo:.1f}s")
        
        for ue_id, dados in report["todos_usuarios"].items():
            ux, uy = self.to_screen(dados["posicao"][0], dados["posicao"][1])
            tag = f"ue_{ue_id}"
            self.canvas.delete(tag)
            if self.img_ue: self.canvas.create_image(ux, uy, image=self.img_ue, tags=tag)
        
        if report["eventos_instantaneos"]:
            for ev in report["eventos_instantaneos"]: self.log(ev, "DEBUG")
            if report.get("handover"): self.log(f"HO UE1 -> T{report['celula_servidora']}", "HO")

        for i in self.rsrp_table.get_children(): self.rsrp_table.delete(i)
        sorted_rsrp = sorted(report["rsrp_foco"].items(), key=lambda x: x[1]['rsrp'], reverse=True)
        for tid, d in sorted_rsrp:
            self.rsrp_table.insert("", "end", values=(f"T{tid}", f"{d['rsrp']:.1f}"))

    def toggle_simulation(self):
        self.running = not self.running
        self.btn_toggle.config(text="Pausar" if self.running else "Retomar")
        if self.running: 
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
            # Força atualização visual da posição após o undo
            for ue in self.engine.usuarios:
                ux, uy = self.to_screen(ue.posicao[0], ue.posicao[1])
                tag = f"ue_{ue.id_usuario}"
                self.canvas.delete(tag)
                if self.img_ue: self.canvas.create_image(ux, uy, image=self.img_ue, tags=tag)
            self.lbl_tempo.config(text=f"Tempo: {self.engine.tempo:.1f}s")

    def run_loop(self):
        if not self.running: return
        if self.engine.paused_on_event:
            self.running = False
            self.btn_toggle.config(text="Retomar")
            self.btn_resume.config(state="normal")
            return

        report = self.engine.step(foco_id=1)
        self.update_gui(report)
        
        if self.engine.tempo >= self.engine.tempo_limite:
            self.running = False
            self.log("Fim da simulação.", "SYS")
            return
        self.root.after(int(self.delta_t * 1000), self.run_loop)

    def load_config(self, config_path):
        with open(config_path) as f:
            config = json.load(f)
        self.root.geometry(f"{config['config_geral_torres']['window_size'][0]}x{config['config_geral_torres']['window_size'][1]}")