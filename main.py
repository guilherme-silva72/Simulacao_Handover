import tkinter as tk
import json
from simulation_engine import SimulationEngine
from handover_controller import HandoverController
from simulation_gui import SimulationApp
from torre import Torre
from usuario import Usuario
from propagation_model import OkumuraHataModel
from bounding_box import BoundingBox

def load_config(path="config.json"):
    with open(path) as f:
        return json.load(f)

def inicializar_componentes(config):
    torres = []
    cfg_geral = config["config_geral_torres"]

    for i, t_cfg in enumerate(config["torres"]):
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
            limite_user=t_cfg.get("limite_user"),
            limites_globais=cfg_geral["limiar_critico_conexao"]
        )
        torres.append(torre)

    return torres

def criar_usuarios(n_usuarios, config, torres, bbox):
    usuarios = []
    trajetoria_json = config["usuarios"][0]["trajetoria"]
    trajetoria_ue = tuple(map(tuple, trajetoria_json))

    for i in range(n_usuarios): 
        ue = Usuario(
            id_usuario=i + 1,
            posicao_inicial=tuple(config["usuarios"][0]["posicao_inicial"]),
            velocidade=config["usuarios"][0]["velocidade"],
            trajetoria=trajetoria_ue,
            torre=torres,
            limite_critico=config["config_geral_torres"]["limiar_critico_conexao"],
            bbox=bbox,
        )
        ue.conectar_a(0) 
        usuarios.append(ue)
    return usuarios

def rodar_simulacao_pura(engine, duracao_maxima):
    """Executa a simulação apenas para coleta de dados no console."""
    while engine.tempo < duracao_maxima:
        engine.step(foco_id=1)

def definir_limites(torres):
    return BoundingBox(torres)

def main():
    config = load_config()
    delta_t = config["simulacao_execucao"]["DELTA_T_SEGUNDOS"]
    duracao_total = config["simulacao_execucao"]["DURACAO_TOTAL_SEGUNDOS"]

    # Inversão da lógica: Agora 's' ativa a interface visual (Tseste)
    escolha = input("Deseja iniciar o modo de teste visual (GUI)? (s/n): ").strip().lower()

    torres = inicializar_componentes(config)
    bbox = definir_limites(torres)
    lista_usuarios = criar_usuarios(50, config, torres, bbox)
    
    controller = HandoverController(torres)
    engine = SimulationEngine(lista_usuarios, torres, controller, delta_t, bbox)

    if escolha == 's':
        # Ativa a interface gráfica para validação visual
        root = tk.Tk()
        app = SimulationApp(root, engine, config)
        root.mainloop()
    else:
        # Executa apenas o processamento numérico (Monte Carlo)
        engine.debug_mode = False
        rodar_simulacao_pura(engine, duracao_total)

if __name__ == "__main__":
    main()