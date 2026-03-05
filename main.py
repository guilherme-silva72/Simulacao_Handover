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
    # --- INICIALIZAÇÃO DAS TORRES ---
    torres = []
    cfg_geral = config["config_geral_torres"]

    for i, t_cfg in enumerate(config["torres"]):
        # Mantendo o seu modelo OkumuraHataModel conforme o main original
        prop_model = OkumuraHataModel(
            frequencia_mhz=900.0,
            potencia_tx_dbm=cfg_geral["potencia_tx"],
            altura_torre_m=50.0,
            altura_ue_m=1.5,
        )

        torre = Torre(
            id_torre=i,
            posicao=t_cfg["posicao"],
            potencia_tx=cfg_geral["potencia_tx"],
            propagation_model=prop_model,
            torres_adjacentes=t_cfg["torres_adjacentes"],
            limiares_ho=t_cfg["limiares_ho"],
            limite_user=t_cfg.get("limite_user")
        )
        torres.append(torre)

    # --- INICIALIZAÇÃO DE MÚLTIPLOS USUÁRIOS ---
    lista_usuarios = []
    
    # Itera sobre a lista "usuarios" do novo config.json
    for u_cfg in config["usuarios"]:
        # Converte a trajetória do JSON (lista de listas) para tupla de tuplas
        trajetoria_ue = tuple(map(tuple, u_cfg["trajetoria"]))

        ue = Usuario(
            id_usuario=u_cfg["id"],
            posicao_inicial=tuple(u_cfg["posicao_inicial"]),
            trajetoria=trajetoria_ue,
            velocidade=u_cfg["velocidade"]
        )
        
        # Define a conexão inicial baseada no JSON
        ue.conectar_a(u_cfg["ligado_a_celula_inicial"])
        lista_usuarios.append(ue)

    # O controlador gerencia a lógica para todas as torres
    controller = HandoverController(torres)

    return torres, lista_usuarios, controller


def main():
    config = load_config()
    delta_t = config["simulacao_execucao"]["DELTA_T_SEGUNDOS"]

    torres, lista_usuarios, controller = inicializar_componentes(config)

    engine = SimulationEngine(lista_usuarios, torres, controller, delta_t)

    root = tk.Tk()
    app = SimulationApp(root, engine, config)
    root.mainloop()


if __name__ == "__main__":
    main()
