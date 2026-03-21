import tkinter as tk
from tkinter import ttk
import os
from PIL import Image, ImageTk


class SimulationApp:

    def __init__(self, root, engine, config):

        self.root = root
        self.root.title("Simulador de Handover - Multi-User")

        self.engine = engine
        self.config = config

        self.delta_t = config['simulacao_execucao']['DELTA_T_SEGUNDOS']
        self.tempo_decorrido = 0.0
        self.running = False

        self.canvas_size = 700
        self.world_size = 10000
        self.scale = self.canvas_size / self.world_size

        self.setup_ui()
        self._carregar_assets()
        self.desenhar_cenario()


    def _carregar_assets(self):

        self.icon_size_ue = (24, 24)
        self.icon_size_tower = (32, 32)

        path_ue = "user_icon.png"
        path_tower = "tower_icon.png"

        try:

            pil_ue = Image.open(path_ue).convert("RGBA")


            pil_ue_res = pil_ue.resize(
                self.icon_size_ue,
                Image.Resampling.LANCZOS
            )

            self.img_ue = ImageTk.PhotoImage(pil_ue_res)

        except Exception as e:

            print(f"Erro ao carregar user_icon.png: {e}")

            self.img_ue = None


        try:

            pil_tower = Image.open(path_tower).convert("RGBA")

            pil_tower_res = pil_tower.resize(
                self.icon_size_tower,
                Image.Resampling.LANCZOS
            )

            self.img_tower = ImageTk.PhotoImage(pil_tower_res)

        except Exception as e:

            print(f"Erro ao carregar tower_icon.png: {e}")

            self.img_tower = None


    def remove_white_background(img, a):

        img = img.convert("RGBA")

        data = img.getdata()

        new_data = []

        for item in data:

            r, g, b, a = item

            if r > 240 and g > 240 and b > 240:
                new_data.append((255, 255, 255, 0))
            else:
                new_data.append(item)

        img.putdata(new_data)

        return img
    
    def to_screen(self, x, y):

        sx = x * self.scale
        sy = self.canvas_size - (y * self.scale)

        return sx, sy



    def setup_ui(self):

        self.main_container = ttk.Frame(self.root, padding="10")
        self.main_container.grid(row=0, column=0, sticky="nsew")

        self.top_frame = ttk.Frame(self.main_container)
        self.top_frame.grid(row=0, column=0, sticky="nsew")

        self.canvas = tk.Canvas(
            self.top_frame,
            width=self.canvas_size,
            height=self.canvas_size,
            bg="white",
            relief="solid",
            borderwidth=1
        )

        self.canvas.pack(side=tk.LEFT, padx=5)

        self.sidebar = ttk.LabelFrame(
            self.top_frame,
            text=" Controles de Simulação ",
            padding="10"
        )

        self.sidebar.pack(side=tk.LEFT, fill=tk.Y, padx=10)

        self.btn_toggle = ttk.Button(
            self.sidebar,
            text="Iniciar",
            command=self.toggle_sim
        )

        self.btn_toggle.pack(fill=tk.X, pady=5)

        self.btn_resume = ttk.Button(
            self.sidebar,
            text="Continuar",
            command=self.resume_from_debug,
            state="disabled"
        )

        self.btn_resume.pack(fill=tk.X, pady=5)

        self.btn_undo = ttk.Button(
            self.sidebar,
            text="⬅ Retroceder Passo",
            command=self.undo_step
        )

        self.btn_undo.pack(fill=tk.X, pady=5)

        ttk.Separator(self.sidebar).pack(fill="x", pady=10)

        self.lbl_tempo = ttk.Label(
            self.sidebar,
            text="Tempo: 0.0s",
            font=("Helvetica", 10, "bold")
        )

        self.lbl_tempo.pack(anchor="w")

        self.lbl_ue_info = ttk.Label(
            self.sidebar,
            text="Conectado: ---",
            foreground="blue"
        )

        self.lbl_ue_info.pack(anchor="w", pady=5)

        self.debug_var = tk.BooleanVar(value=True)

        self.chk_debug = ttk.Checkbutton(
            self.sidebar,
            text="Pausar no Breakpoint",
            variable=self.debug_var,
            command=self.update_debug_mode
        )

        self.chk_debug.pack(anchor="w", pady=10)

        ttk.Label(
            self.sidebar,
            text="Níveis de Sinal (RSRP)",
            font=("Helvetica", 9, "bold")
        ).pack(pady=(10, 0))

        self.tree_frame = ttk.Frame(self.sidebar)
        self.tree_frame.pack(fill=tk.BOTH, expand=True, pady=5)

        self.rsrp_table = ttk.Treeview(
            self.tree_frame,
            columns=("ID", "RSRP"),
            show="headings",
            height=8
        )

        self.rsrp_table.heading("ID", text="Torre")
        self.rsrp_table.heading("RSRP", text="RSRP (dBm)")

        self.rsrp_table.column("ID", width=60, anchor="center")
        self.rsrp_table.column("RSRP", width=100, anchor="center")

        self.rsrp_table.pack(side=tk.LEFT, fill=tk.BOTH)

        rsrp_scroll = ttk.Scrollbar(
            self.tree_frame,
            orient="vertical",
            command=self.rsrp_table.yview
        )

        rsrp_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.rsrp_table.configure(yscrollcommand=rsrp_scroll.set)

        self.log_frame = ttk.LabelFrame(
            self.main_container,
            text=" Terminal de Eventos "
        )

        self.log_frame.grid(row=1, column=0, sticky="ew", pady=10)

        self.terminal = tk.Text(
            self.log_frame,
            height=10,
            bg="#1e1e1e",
            fg="#d4d4d4",
            font=("Consolas", 10)
        )

        self.terminal.pack(fill=tk.BOTH, side=tk.LEFT, expand=True, padx=5, pady=5)

        scroll = ttk.Scrollbar(
            self.log_frame,
            command=self.terminal.yview
        )

        scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.terminal.config(yscrollcommand=scroll.set)

        self.terminal.tag_config("HO", foreground="#e74c3c", font=("Consolas", 10, "bold"))
        self.terminal.tag_config("SYS", foreground="#3498db")
        self.terminal.tag_config("DEBUG", foreground="#f1c40f")



    def log(self, msg, tag="SYS"):

        self.terminal.insert(tk.END, f"> {msg}\n", tag)
        self.terminal.see(tk.END)



    def update_debug_mode(self):

        self.engine.debug_mode = self.debug_var.get()

        if not self.engine.debug_mode and self.engine.paused_on_event:
            self.resume_from_debug()

        status = "Ativado" if self.engine.debug_mode else "Desativado"

        self.log(f"Modo Debug {status}", "DEBUG")



    def toggle_sim(self):

        self.running = not self.running

        self.btn_toggle.config(
            text="Pausar" if self.running else "Retomar"
        )

        if self.running:
            self.step()



    def resume_from_debug(self):

        self.engine.resume_debug()

        self.btn_resume.config(state="disabled")

        self.log("Breakpoint liberado. Retomando simulação...", "SYS")

        if not self.running:
            self.toggle_sim()



    def undo_step(self):

        if self.engine.undo():

            self.tempo_decorrido = self.engine.tempo

            self.lbl_tempo.config(
                text=f"Tempo: {self.tempo_decorrido:.1f}s"
            )

            for ue in self.engine.usuarios:

                ux, uy = self.to_screen(*ue.posicao)

                self.canvas.coords(
                    self.ue_markers[ue.id_usuario],
                    ux,
                    uy
                )

                serv_id = ue.ligado_a_celula

                if serv_id is not None:

                    tx, ty = self.to_screen(
                        *self.engine.torres[serv_id].posicao
                    )

                    self.canvas.coords(
                        self.conn_lines[ue.id_usuario],
                        ux, uy, tx, ty
                    )

                    self.canvas.itemconfig(
                        self.conn_lines[ue.id_usuario],
                        state="normal"
                    )

                else:

                    self.canvas.itemconfig(
                        self.conn_lines[ue.id_usuario],
                        state="hidden"
                    )

            self.log(
                f"Voltando ao breakpoint: {self.tempo_decorrido:.1f}s",
                "DEBUG"
            )

        else:

            self.log("Nenhum breakpoint encontrado.", "DEBUG")



    def step(self):

        if not self.running:
            return

        if self.engine.paused_on_event:

            self.btn_resume.config(state="normal")

            self.running = False

            self.btn_toggle.config(text="Retomar")

            return

        foco_id = self.engine.usuarios[0].id_usuario

        report = self.engine.step(foco_id=foco_id)

        if not report:

            self.root.after(20, self.step)

            return

        self._update_ui_elements(report)

        if report["eventos_instantaneos"]:

            for ev in report["eventos_instantaneos"]:

                self.log(
                    f"EVENTO: {ev} em {self.engine.tempo:.1f}s",
                    "DEBUG"
                )

            if report.get("handover"):

                self.log(
                    f"HANDOVER: UE{foco_id} -> Torre {report['celula_servidora']}",
                    "HO"
                )

        self.root.after(20, self.step)



    def _update_ui_elements(self, report):

        self.lbl_tempo.config(text=f"Tempo: {self.engine.tempo:.1f}s")

        # Atualiza visualmente apenas os usuários que possuem marcadores criados
        for ue_id, dados in report["todos_usuarios"].items():
            if ue_id in self.ue_markers:
                ux, uy = self.to_screen(*dados["posicao"])
                self.canvas.coords(self.ue_markers[ue_id], ux, uy)

                serv_id = dados["servidora"]
                if serv_id is not None:
                    tx, ty = self.to_screen(*self.engine.torres[serv_id].posicao)
                    self.canvas.coords(self.conn_lines[ue_id], ux, uy, tx, ty)
                    self.canvas.itemconfig(self.conn_lines[ue_id], state="normal")
                else:
                    self.canvas.itemconfig(self.conn_lines[ue_id], state="hidden")
        for i in self.rsrp_table.get_children():
            self.rsrp_table.delete(i)

        sorted_rsrp = sorted(
            report["rsrp_foco"].items(),
            key=lambda x: x[1]['rsrp'],
            reverse=True
        )

        for tid, d in sorted_rsrp:

            self.rsrp_table.insert(
                "",
                "end",
                values=(f"T{tid}", f"{d['rsrp']:.1f}")
            )



    def desenhar_cenario(self):

        self.tower_markers = {}

        for t_id, t in self.engine.torres.items():

            sx, sy = self.to_screen(
                t.posicao[0],
                t.posicao[1]
            )

            marker = self.canvas.create_image(
                sx,
                sy,
                image=self.img_tower
            )

            self.canvas.create_text(
                sx,
                sy + 25,
                text=f"T{t.id_torre}",
                font=("Arial", 8, "bold")
            )

            self.tower_markers[t.id_torre] = marker


        self.ue_markers = {}
        self.conn_lines = {}

        # Pegamos apenas o primeiro usuário da lista para exibição visual
        if self.engine.usuarios:
            ue_foco = self.engine.usuarios[0]
            ux, uy = self.to_screen(ue_foco.posicao[0], ue_foco.posicao[1])

            marker = self.canvas.create_image(ux, uy, image=self.img_ue)
            self.ue_markers[ue_foco.id_usuario] = marker

            self.conn_lines[ue_foco.id_usuario] = self.canvas.create_line(
                ux, uy, ux, uy, fill="green", dash=(4, 4), state="hidden"
            )