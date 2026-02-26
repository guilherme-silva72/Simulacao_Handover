import tkinter as tk
from tkinter import ttk


class SimulationApp:
    def __init__(self, root, engine, config):
        self.root = root
        self.root.title("Simulador de Handover em Tempo Real")

        self.engine = engine
        self.config = config

        self.delta_t = config['simulacao_execucao']['DELTA_T_SEGUNDOS']
        self.tempo_decorrido = 0.0
        self.running = False

        self.canvas_size = 800
        self.world_size = 10000
        self.scale = self.canvas_size / self.world_size

        self.setup_ui()
        self.desenhar_cenario()

    # ---------------- COORDENADAS ----------------
    def to_screen(self, x, y):
        return x * self.scale, self.canvas_size - (y * self.scale)

    # ---------------- UI ----------------
    def setup_ui(self):
        self.main_frame = ttk.Frame(self.root, padding="10")
        self.main_frame.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(
            self.main_frame,
            width=self.canvas_size,
            height=self.canvas_size,
            bg="#f0f0f0",
            borderwidth=2,
            relief="ridge"
        )
        self.canvas.pack(side=tk.LEFT, padx=5)

        self.sidebar = ttk.Frame(self.main_frame, width=220)
        self.sidebar.pack(side=tk.RIGHT, fill=tk.Y, padx=10)

        self.btn_toggle = ttk.Button(self.sidebar, text="Iniciar Simulação", command=self.toggle_sim)
        self.btn_toggle.pack(pady=10, fill=tk.X)

        self.lbl_tempo = ttk.Label(self.sidebar, text="Tempo: 0.0s", font=("Helvetica", 10, "bold"))
        self.lbl_tempo.pack(pady=5)

        self.lbl_sinal_atual = ttk.Label(self.sidebar, text="Sinal Servidor: --- dBm", foreground="green")
        self.lbl_sinal_atual.pack(pady=2)

        self.lbl_melhor_vizinha = ttk.Label(self.sidebar, text="Melhor Vizinha: ---", foreground="darkblue")
        self.lbl_melhor_vizinha.pack(pady=2)

        self.lbl_sinal_vizinha = ttk.Label(self.sidebar, text="Sinal Vizinha: --- dBm", foreground="darkblue")
        self.lbl_sinal_vizinha.pack(pady=2)

        ttk.Separator(self.sidebar).pack(fill='x', pady=5)

        self.lbl_torre = ttk.Label(self.sidebar, text="Conectado: ---", foreground="blue")
        self.lbl_torre.pack(pady=5)

        self.log_text = tk.Text(self.sidebar, height=6, width=28, font=("Consolas", 8))
        self.log_text.pack(pady=5)

    # ---------------- DESENHO INICIAL ----------------
    def desenhar_cenario(self):
        self.tower_markers = {}
        self.torres_labels = {}

        # Torres no mapa + painel lateral
        for t in self.engine.torres:
            sx, sy = self.to_screen(*t.posicao)
            marker = self.canvas.create_oval(sx-6, sy-6, sx+6, sy+6, fill="gray")
            self.canvas.create_text(sx, sy+15, text=f"T{t.id_torre}", font=("Arial", 8))
            self.tower_markers[t.id_torre] = marker

            lbl = ttk.Label(self.sidebar, text=f"T{t.id_torre}: ---", font=("Consolas", 8))
            lbl.pack(anchor="w")
            self.torres_labels[t.id_torre] = lbl

        ttk.Separator(self.sidebar).pack(fill='x', pady=5)

        # Estados contínuos
        ttk.Label(self.sidebar, text="Estados Ativos", font=("Helvetica", 9, "bold")).pack()
        self.state_labels = {
            "A1": ttk.Label(self.sidebar, text="A1: ---"),
            "A2": ttk.Label(self.sidebar, text="A2: ---"),
            "A4": ttk.Label(self.sidebar, text="A4: ---")
        }
        for lbl in self.state_labels.values():
            lbl.pack(anchor="w")

        ttk.Separator(self.sidebar).pack(fill='x', pady=5)

        # Eventos instantâneos
        ttk.Label(self.sidebar, text="Eventos Disparados", font=("Helvetica", 9, "bold")).pack()
        self.event_log = tk.Text(self.sidebar, height=6, width=28, font=("Consolas", 8))
        self.event_log.pack(pady=5)

        ttk.Separator(self.sidebar).pack(fill='x', pady=5)

        ttk.Label(
            self.sidebar,
            text="Time To Trigger",
            font=("Helvetica", 9, "bold")
        ).pack()


        self.ttt_labels = {

            "A3": ttk.Label(self.sidebar, text="A3: ---"),

            "A5": ttk.Label(self.sidebar, text="A5: ---")

        }

        for lbl in self.ttt_labels.values():

            lbl.pack(anchor="w")

        # UE e linha de conexão
        ux, uy = self.to_screen(*self.engine.ue.posicao)
        self.ue_marker = self.canvas.create_oval(ux-6, uy-6, ux+6, uy+6, fill="red", outline="white", width=2)
        self.conn_line = self.canvas.create_line(ux, uy, ux, uy, fill="green", dash=(4, 4))

    # ---------------- CONTROLE ----------------
    def toggle_sim(self):
        self.running = not self.running
        self.btn_toggle.config(text="Pausar" if self.running else "Retomar")
        if self.running:
            self.step()

    # ---------------- LOOP PRINCIPAL ----------------
    def step(self):
        if not self.running:
            return

        report = self.engine.step()
        eventos_continuos = set(report["eventos_continuos"])
        eventos_instantaneos = report["eventos_instantaneos"]
        ttt = report["ttt"]

        self.tempo_decorrido += self.delta_t
        self.lbl_tempo.config(text=f"Tempo: {self.tempo_decorrido:.1f}s")

        # UE
        ux, uy = self.to_screen(*report["posicao_ue"])
        self.canvas.coords(self.ue_marker, ux-6, uy-6, ux+6, uy+6)

        # Torre servidora
        serv_id = report["celula_servidora"]
        serv_torre = next(t for t in self.engine.torres if t.id_torre == serv_id)
        tx, ty = self.to_screen(*serv_torre.posicao)
        self.canvas.coords(self.conn_line, ux, uy, tx, ty)

        self.lbl_sinal_atual.config(text=f"T{serv_id}: {report['rsrp_serv']:.1f} dBm")
        self.lbl_melhor_vizinha.config(text=f"Melhor Vizinha: T{report['melhor_vizinha']}")
        self.lbl_sinal_vizinha.config(text=f"Sinal Vizinha: {report['rsrp_vizinha']:.1f} dBm")
        self.lbl_torre.config(text=f"Conectado: T{serv_id}")

        # Atualiza torres
        melhor_vizinha = report["melhor_vizinha"]
        for tid, dados in report["todas_torres"].items():
            self.torres_labels[tid].config(
                text=f"T{tid}: {dados['rsrp']:.1f} dBm | {dados['rsrq']:.1f} dB | {dados['dist']:.0f} m"
            )

            cor = "gray"
            if tid == serv_id:
                cor = "blue"
            elif tid == melhor_vizinha:
                cor = "green"
            if tid == serv_id and "A2" in eventos_continuos:
                cor = "red"

            self.canvas.itemconfig(self.tower_markers[tid], fill=cor)

        # Estados contínuos
        for ev in ["A1", "A2", "A4"]:
            if ev in eventos_continuos:
                self.state_labels[ev].config(text=f"{ev}: ATIVO", foreground="red")
            else:
                self.state_labels[ev].config(text=f"{ev}: ---", foreground="black")

        # Eventos instantâneos
        for ev in eventos_instantaneos:
            self.event_log.insert(tk.END, f"[{self.tempo_decorrido:.1f}s] {ev} disparado\n")
            self.event_log.see(tk.END)

        # Log de HO
        if report["handover"]:
            self.log_text.insert(tk.END, f"[{self.tempo_decorrido:.1f}s] HO → T{serv_id}\n")
            self.log_text.see(tk.END)

        # ---------------- TTT ----------------

        for evento in ["A3", "A5"]:

            valor = ttt.get(evento, 0.0)

            limite = self.engine.controller.ttt[evento]

            if valor > 0:

                self.ttt_labels[evento].config(

                    text=f"{evento}: {valor:.2f} / {limite:.2f}s",

                    foreground="orange"

                )

            else:

                self.ttt_labels[evento].config(

                    text=f"{evento}: ---",

                    foreground="black"

                )

        self.root.after(20, self.step)