import tkinter as tk
import json
from simulation_engine import SimulationEngine
from handover_controller import HandoverController
from simulation_gui import SimulationApp
from torre import Torre
from usuario import Usuario
from propagation_model import OkumuraHataModel
from mobility_model import StraightLineModel


def load_config(path="config.json"):
    with open(path) as f:
        return json.load(f)


def inicializar_componentes(config):
    torres = []
    cfg = config["config_geral_torres"]

    for i, t_cfg in enumerate(config["torres"]):
        prop_model = OkumuraHataModel(
            frequencia_mhz=900.0,
            potencia_tx_dbm=cfg["potencia_tx"],
            altura_torre_m=50.0,
            altura_ue_m=1.5,
        )

        torre = Torre(
            id_torre=i,
            posicao=t_cfg["posicao"],
            potencia_tx=cfg["potencia_tx"],
            propagation_model=prop_model,
            torres_adjacentes=t_cfg["torres_adjacentes"],
            limiares_ho=t_cfg["limiares_ho"]
        )
        torres.append(torre)

    u_cfg = config["usuario"]

    mobility = StraightLineModel(
        posicao_inicial=tuple(u_cfg["posicao_inicial"]),
        velocidade=u_cfg["velocidade"],
        direcao=(1, 0),
    )

    ue = Usuario(
        id_usuario=1,
        posicao_inicial=tuple(u_cfg["posicao_inicial"]),
        mobility_model=mobility,
    )

    controller = HandoverController(torres)

    return torres, ue, controller


def main():
    config = load_config()
    delta_t = config["simulacao_execucao"]["DELTA_T_SEGUNDOS"]

    torres, ue, controller = inicializar_componentes(config)

    engine = SimulationEngine(ue, torres, controller, delta_t)

    ue.conectar_a(config["usuario"]["ligado_a_celula_inicial"])

    root = tk.Tk()
    app = SimulationApp(root, engine, config)
    root.mainloop()


if __name__ == "__main__":
    main()
