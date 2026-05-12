import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
import os
import statistics
import tkinter as tk

from config import load_project_config
from monte_carlo import MonteCarlo
from simulation_engine import SimulationEngine
from handover_controller import HandoverController
from simulation_gui import SimulationApp
from torre import Torre
from usuario import Usuario
from propagation_model import OkumuraHataModel
from bounding_box import BoundingBox


RODADAS_VALIDACAO_MONTE_CARLO = 10
WORKERS_MONTE_CARLO_PADRAO = min(6, os.cpu_count() or 1)


def inicializar_componentes(simulation_config):
    torres = []
    runtime = simulation_config.runtime

    for tower_cfg in simulation_config.torres:
        prop_model = OkumuraHataModel(
            frequencia_mhz=900.0,
            potencia_tx_dbm=runtime.potencia_tx,
            altura_torre_m=50.0,
            altura_ue_m=1.5,
        )
        torre = Torre(
            tower_config=tower_cfg,
            propagation_model=prop_model,
            limite_critico_global=runtime.limiar_critico_conexao,
        )
        torres.append(torre)

    return torres


def criar_usuarios(n_usuarios, simulation_config, torres, bbox, modelo_mobilidade="rwp_codigo"):
    usuarios = []
    usuarios_configurados = simulation_config.usuarios[:n_usuarios]

    if len(usuarios_configurados) < n_usuarios:
        raise ValueError("Quantidade de usuarios solicitada excede a configuracao disponivel.")

    for user_cfg in usuarios_configurados:
        ue = Usuario(
            user_config=user_cfg,
            torre=torres,
            limite_critico=simulation_config.runtime.limiar_critico_conexao,
            bbox=bbox,
            modelo_mobilidade=modelo_mobilidade,
        )
        usuarios.append(ue)
    return usuarios


def definir_limites(torres):
    return BoundingBox(torres)


def montar_engine(simulation_config, modelo_mobilidade="rwp_codigo", limite_duplas_destino=None):
    torres = inicializar_componentes(simulation_config)
    bbox = definir_limites(torres)
    lista_usuarios = criar_usuarios(1, simulation_config, torres, bbox, modelo_mobilidade=modelo_mobilidade)
    controller = HandoverController(torres, simulation_config)
    engine = SimulationEngine(
        lista_usuarios,
        torres,
        controller,
        simulation_config,
        bbox,
        limite_duplas_destino=limite_duplas_destino,
    )
    return engine


def rodar_simulacao_pura(engine, exibir_contador_destinos=False):
    ultimo_total_destinos = None
    if exibir_contador_destinos:
        ultimo_total_destinos = engine.obter_total_destinos()
        print(engine._mensagem_progresso())

    while not engine.atingiu_criterio_parada():
        engine.step(foco_id=1)
        if exibir_contador_destinos:
            total_destinos = engine.obter_total_destinos()
            if total_destinos != ultimo_total_destinos:
                print(engine._mensagem_progresso())
                ultimo_total_destinos = total_destinos


def _ler_float_input(mensagem):
    while True:
        valor = input(mensagem).strip().replace(",", ".")
        try:
            return float(valor)
        except ValueError:
            print("Valor invalido. Digite um numero.")


def solicitar_destino_manual_console(engine, ue_id=1):
    ue = next((usuario for usuario in engine.usuarios if usuario.id_usuario == ue_id), None)
    if ue is None:
        raise ValueError(f"UE {ue_id} nao encontrado.")

    print(
        "Informe o proximo destino do UE dentro da BoundingBox do RWP: "
        f"x em [{engine.bbox.x_min:.2f}, {engine.bbox.x_max:.2f}] e "
        f"y em [{engine.bbox.y_min:.2f}, {engine.bbox.y_max:.2f}]"
    )

    while True:
        x = _ler_float_input("x: ")
        y = _ler_float_input("y: ")

        if not ue.coordenada_manual_valida(x, y):
            print("Coordenadas invalidas: ponto fora da BoundingBox de disponibilidade do RWP.")
            continue

        engine.fornecer_destino_manual(ue_id, x, y)
        engine.resume_debug()
        print(f"Novo destino definido para UE{ue_id}: ({x:.2f}, {y:.2f})")
        return


def rodar_simulacao_manual_console(engine):
    if engine.tem_usuario_aguardando_destino():
        solicitar_destino_manual_console(engine)

    while not engine.atingiu_criterio_parada():
        engine.step(foco_id=1)
        if engine.tem_usuario_aguardando_destino() and not engine.atingiu_criterio_parada():
            solicitar_destino_manual_console(engine)


def rodar_simulacao_console_automatica(simulation_config, modelo_mobilidade):
    engine = montar_engine(
        simulation_config,
        modelo_mobilidade=modelo_mobilidade,
        limite_duplas_destino=None,
    )
    engine.debug_mode = False
    rodar_simulacao_pura(engine, exibir_contador_destinos=False)


def salvar_relatorio_ping_pongs_txt(resultados_rodadas, caminho):
    if not resultados_rodadas:
        return

    with open(caminho, "w", encoding="utf-8") as arquivo:
        arquivo.write("Relatorio de validacao Monte Carlo\n")
        configuracoes = sorted(set(resultado["configuracao"] for resultado in resultados_rodadas))

        for configuracao in configuracoes:
            resultados_configuracao = [
                resultado for resultado in resultados_rodadas
                if resultado["configuracao"] == configuracao
            ]
            ping_pongs = [resultado["ping_pongs"] for resultado in resultados_configuracao]
            handovers_totais = sum(resultado["handovers_totais"] for resultado in resultados_configuracao)
            ping_pongs_totais = sum(ping_pongs)
            rodadas_totais = sum(resultado["duplas_processadas"] for resultado in resultados_configuracao)
            percentual_ping_pongs = (
                (ping_pongs_totais / float(rodadas_totais)) * 100.0
                if rodadas_totais > 0
                else 0.0
            )
            desvio_padrao = statistics.stdev(ping_pongs) if len(ping_pongs) > 1 else 0.0

            arquivo.write(f"\nConfiguracao: {configuracao}\n")
            arquivo.write(f"Execucoes: {len(resultados_configuracao)}\n")
            arquivo.write(f"Rodadas totais: {rodadas_totais}\n")
            arquivo.write(f"Handovers totais: {handovers_totais}\n")
            arquivo.write(f"Ping-pongs: {ping_pongs_totais}\n")
            arquivo.write(f"Percentual de ping-pongs por rodada: {percentual_ping_pongs:.6f}%\n")
            arquivo.write(f"Desvio padrao de ping-pongs: {desvio_padrao:.6f}\n")
            for resultado in resultados_configuracao:
                percentual_rodada = resultado["probabilidade_ping_pong_empirica"] * 100.0
                arquivo.write(
                    f"Rodada {resultado['rodada']}: "
                    f"rodadas={resultado['duplas_processadas']}, "
                    f"handovers_totais={resultado['handovers_totais']}, "
                    f"ping_pongs={resultado['ping_pongs']}, "
                    f"percentual={percentual_rodada:.6f}%\n"
                )

    print(f"Relatorio de ping-pongs salvo em: {caminho}")


def executar_rodada_monte_carlo(args):
    simulation_base, modelo_mobilidade, limite_duplas_destino, rodada, total_rodadas = args
    if modelo_mobilidade == "manual":
        raise ValueError("A validacao Monte Carlo simplificada requer um modo automatico de mobilidade.")

    simulador = MonteCarlo(
        simulation_config=simulation_base,
        quantidade_duplas=limite_duplas_destino,
        rodada_atual=rodada,
        total_rodadas=total_rodadas,
        seed=rodada,
    )
    simulation_config_mc = simulador.simulation_config
    resultado = simulador.executar()
    resultado.update(
        {
            "configuracao": "config_geral_torres",
            "ttt_padrao_segundos": simulation_config_mc.runtime.ttt_padrao_segundos,
            "tempo_critico_ping_pong_s": simulation_config_mc.runtime.tempo_critico_ping_pong_segundos,
            "limiar_critico_conexao_dBm": simulation_config_mc.runtime.limiar_critico_conexao,
            "velocidade_ue_ms": simulation_config_mc.usuario_principal.velocidade,
            "a3_margem_dB": simulation_config_mc.torres[0].limiares_ho.a3_margem,
        }
    )
    return resultado


def imprimir_resultado_rodada(resultado, total_rodadas):
    percentual_ping_pongs = resultado["probabilidade_ping_pong_empirica"] * 100.0
    print(
        f"    rodada={resultado['rodada']}/{total_rodadas}  "
        f"rodadas={resultado['duplas_processadas']}  "
        f"handovers_totais={resultado['handovers_totais']}  "
        f"ping_pongs={resultado['ping_pongs']}  "
        f"percentual={percentual_ping_pongs:.6f}%"
    )


def rodar_monte_carlo(project_config, modelo_mobilidade="rwp_codigo", limite_duplas_destino=None, workers=None):
    simulation_base = project_config.simulacao_base
    if not isinstance(limite_duplas_destino, int) or limite_duplas_destino <= 0:
        raise ValueError("Monte Carlo simplificado requer --limite-duplas-destino com valor positivo.")
    if modelo_mobilidade == "manual":
        raise ValueError("Monte Carlo simplificado requer um modelo automatico de mobilidade.")

    resultados = []
    resultados_rodadas = []
    total_rodadas = RODADAS_VALIDACAO_MONTE_CARLO

    print(
        "Configuracao unica | "
        f"ttt={simulation_base.runtime.ttt_padrao_segundos}s  "
        f"ping_pong={simulation_base.runtime.tempo_critico_ping_pong_segundos}s  "
        f"limiar={simulation_base.runtime.limiar_critico_conexao}dBm  "
        f"vel={simulation_base.usuario_principal.velocidade}m/s  "
        f"a3={simulation_base.torres[0].limiares_ho.a3_margem}dB  "
        f"duplas_por_rodada={limite_duplas_destino}"
    )

    workers = workers or WORKERS_MONTE_CARLO_PADRAO
    workers = max(1, min(int(workers), total_rodadas))
    print(f"Executando Monte Carlo com {workers} processos.")

    tarefas = [
        (simulation_base, modelo_mobilidade, limite_duplas_destino, rodada, total_rodadas)
        for rodada in range(1, total_rodadas + 1)
    ]
    resultados_por_rodada = {}
    with ProcessPoolExecutor(max_workers=workers) as executor:
        futuros = {
            executor.submit(executar_rodada_monte_carlo, tarefa): tarefa[3]
            for tarefa in tarefas
        }
        for futuro in as_completed(futuros):
            resultado = futuro.result()
            resultados_por_rodada[resultado["rodada"]] = resultado
            imprimir_resultado_rodada(resultado, total_rodadas)

    resultados = [
        resultados_por_rodada[rodada]
        for rodada in sorted(resultados_por_rodada)
    ]
    resultados_rodadas = list(resultados)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if resultados_rodadas:
        salvar_relatorio_ping_pongs_txt(
            resultados_rodadas,
            f"resultado_ping_pong_monte_carlo_2d_bbox_{timestamp}.txt",
        )


def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "Executa a simulacao de handover. "
            "Por padrao inicia em GUI com escolha manual de trajetoria."
        )
    )
    parser.add_argument(
        "--modo",
        choices=("gui", "console"),
        default="gui",
        help="Modo de execucao da simulacao. Padrao: gui.",
    )
    parser.add_argument(
        "--mobilidade",
        choices=("manual", "rwp_codigo", "rwp_linear"),
        default="manual",
        help="Modelo de mobilidade do UE. Padrao: manual.",
    )
    parser.add_argument(
        "--limite-duplas-destino",
        type=int,
        default=None,
        help=(
            "Encerra a simulacao quando o UE atingir essa quantidade de duplas de destinos "
            "(2 destinos por dupla), em vez de usar o tempo como criterio principal."
        ),
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=WORKERS_MONTE_CARLO_PADRAO,
        help=(
            "Quantidade de processos para o Monte Carlo em modo console. "
            f"Padrao: {WORKERS_MONTE_CARLO_PADRAO}."
        ),
    )
    return parser.parse_args()


def main():
    args = parse_args()
    project_config = load_project_config()
    simulation_config = project_config.simulacao_base

    if args.modo == "gui":
        engine = montar_engine(
            simulation_config,
            modelo_mobilidade=args.mobilidade,
            limite_duplas_destino=args.limite_duplas_destino,
        )
        root = tk.Tk()
        app = SimulationApp(root, engine, simulation_config)
        root.mainloop()
        return

    if args.mobilidade == "manual":
        print("Modo manual selecionado: executando uma simulacao unica com coordenadas interativas.")
        engine = montar_engine(
            simulation_config,
            modelo_mobilidade=args.mobilidade,
            limite_duplas_destino=args.limite_duplas_destino,
        )
        engine.debug_mode = False
        rodar_simulacao_manual_console(engine)
        return

    if args.limite_duplas_destino is None:
        rodar_simulacao_console_automatica(
            simulation_config,
            modelo_mobilidade=args.mobilidade,
        )
        return

    rodar_monte_carlo(
        project_config,
        modelo_mobilidade=args.mobilidade,
        limite_duplas_destino=args.limite_duplas_destino,
        workers=args.workers,
    )


if __name__ == "__main__":
    main()
