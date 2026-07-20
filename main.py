import argparse
import csv
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from datetime import datetime
import os
import random
import shutil
import statistics
import tkinter as tk

import numpy as np

from config import load_project_config
from monte_carlo import MonteCarlo
from temporal_fading_simulator import TemporalFadingSimulator
from simulation_engine import SimulationEngine
from handover_controller import HandoverController
from simulation_gui import SimulationApp
from torre import Torre
from usuario import Usuario
from propagation_model import OkumuraHataModel
from bounding_box import BoundingBox


RODADAS_VALIDACAO_MONTE_CARLO = 10
WORKERS_MONTE_CARLO_PADRAO = min(6, os.cpu_count() or 1)
PASTA_RESULTADOS = "resultados"
DISTANCIA_MIN_TORRES_HANDOVER_M = 600.0
DISTANCIA_MAX_TORRES_HANDOVER_M = 1100.0


def caminho_resultado(tipo_execucao, nome_arquivo):
    pasta = os.path.join(PASTA_RESULTADOS, tipo_execucao)
    os.makedirs(pasta, exist_ok=True)
    return os.path.join(pasta, nome_arquivo)


def salvar_csv(linhas, caminho, campos=None):
    if not linhas:
        return

    if campos is None:
        campos = []
        vistos = set()
        for linha in linhas:
            for chave in linha:
                if chave not in vistos:
                    campos.append(chave)
                    vistos.add(chave)

    with open(caminho, "w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=campos, extrasaction="ignore")
        escritor.writeheader()
        escritor.writerows(linhas)

    print(f"Resultados salvos em: {caminho}")


def _migrar_csv_para_campos(caminho, campos):
    with open(caminho, encoding="utf-8", newline="") as arquivo:
        leitor = csv.reader(arquivo)
        try:
            cabecalho_antigo = next(leitor)
        except StopIteration:
            return
        linhas_antigas = list(leitor)

    if cabecalho_antigo == list(campos):
        return

    faltantes = [campo for campo in campos if campo not in cabecalho_antigo]
    linhas_migradas = []
    for linha_antiga in linhas_antigas:
        if len(linha_antiga) == len(campos):
            linha = dict(zip(campos, linha_antiga))
        else:
            linha = dict(zip(cabecalho_antigo, linha_antiga[:len(cabecalho_antigo)]))
            extras = linha_antiga[len(cabecalho_antigo):]
            for campo, valor in zip(faltantes, extras):
                linha[campo] = valor
        linhas_migradas.append({campo: linha.get(campo, "") for campo in campos})

    backup = caminho + ".bak"
    if not os.path.exists(backup):
        shutil.copyfile(caminho, backup)
    salvar_csv(linhas_migradas, caminho, campos=campos)


def anexar_csv(linhas, caminho, campos):
    if not linhas:
        return
    novo_arquivo = not os.path.exists(caminho) or os.path.getsize(caminho) == 0
    if not novo_arquivo:
        _migrar_csv_para_campos(caminho, campos)
    with open(caminho, "a", encoding="utf-8", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=campos, extrasaction="ignore")
        if novo_arquivo:
            escritor.writeheader()
        escritor.writerows(linhas)


def _normalizar_nome_pasta_resultado(nome):
    if _texto_vazio(nome):
        return "json_cenarios"
    nome = _normalizar_nome_coluna(nome)
    partes = [
        parte
        for parte in nome.split("/")
        if parte and parte not in (".", "..")
    ]
    return os.path.join(*partes) if partes else "json_cenarios"


def _texto_vazio(valor):
    return valor is None or str(valor).strip() == ""


def _normalizar_nome_coluna(nome):
    return str(nome or "").strip().lower().replace("-", "_").replace(" ", "_")


def _parse_bool(valor, padrao=None):
    if _texto_vazio(valor):
        return padrao
    texto = str(valor).strip().lower()
    if texto in ("1", "true", "sim", "s", "yes", "y", "on"):
        return True
    if texto in ("0", "false", "nao", "não", "n", "no", "off"):
        return False
    raise ValueError(f"Valor booleano invalido: {valor}")


def _parse_float(valor, padrao=None):
    if _texto_vazio(valor):
        return padrao
    if isinstance(valor, bool):
        raise ValueError(f"Valor numerico invalido: {valor}")
    return float(str(valor).strip().replace(",", "."))


def _parse_int(valor, padrao=None):
    parsed = _parse_float(valor, padrao=None)
    return padrao if parsed is None else int(parsed)


def _fixar_seed_execucao(seed):
    if seed is None:
        return
    seed = int(seed)
    random.seed(seed)
    np.random.seed(seed % (2**32 - 1))


def _configuracao_com_seed(simulation_config, seed):
    if seed is None:
        return simulation_config
    fading = replace(simulation_config.fading, seed=int(seed))
    return replace(simulation_config, fading=fading)


def _seed_execucao(linha, rodada):
    seed_base = _parse_int(
        _obter(linha, "seed", "semente", "seed_base", "semente_base", padrao=12345),
        padrao=12345,
    )
    if seed_base is None:
        return None
    return int(seed_base) + int(rodada) - 1


def _distancia_pontos(p0, p1):
    return float(((p0[0] - p1[0]) ** 2 + (p0[1] - p1[1]) ** 2) ** 0.5)


def _centro_torres(simulation_config):
    xs = [torre.posicao[0] for torre in simulation_config.torres]
    ys = [torre.posicao[1] for torre in simulation_config.torres]
    return (sum(xs) / len(xs), sum(ys) / len(ys))


def _amostrar_ponto_no_circulo(rng, centro, raio, world_size):
    angulo = rng.uniform(0.0, 2.0 * np.pi)
    distancia = raio * (rng.random() ** 0.5)
    x = centro[0] + (distancia * np.cos(angulo))
    y = centro[1] + (distancia * np.sin(angulo))
    if x < 0.0 or y < 0.0 or x > world_size[0] or y > world_size[1]:
        return None
    return (float(round(x)), float(round(y)))


def _posicoes_respeitam_distancias(posicoes, distancia_min, distancia_max):
    for indice, p0 in enumerate(posicoes):
        for p1 in posicoes[indice + 1:]:
            distancia = _distancia_pontos(p0, p1)
            if distancia < distancia_min or distancia > distancia_max:
                return False
    return True


def gerar_posicoes_torres_aleatorias(
    simulation_config,
    *,
    seed,
    distancia_min=None,
    distancia_max=None,
    centro=None,
    raio=None,
):
    distancia_min = (
        DISTANCIA_MIN_TORRES_HANDOVER_M
        if distancia_min is None
        else float(distancia_min)
    )
    distancia_max = (
        DISTANCIA_MAX_TORRES_HANDOVER_M
        if distancia_max is None
        else float(distancia_max)
    )
    if distancia_min <= 0.0 or distancia_max <= distancia_min:
        raise ValueError("Distancias de torres invalidas: use 0 < distancia_min < distancia_max.")

    centro = _centro_torres(simulation_config) if centro is None else centro
    raio = (distancia_max / 2.0) if raio is None else float(raio)
    world_size = simulation_config.runtime.world_size
    rng = random.Random(seed)
    quantidade = len(simulation_config.torres)

    for _ in range(5000):
        posicoes = []
        for _ in range(quantidade):
            ponto = _amostrar_ponto_no_circulo(rng, centro, raio, world_size)
            if ponto is None:
                break
            posicoes.append(ponto)
        if len(posicoes) == quantidade and _posicoes_respeitam_distancias(
            posicoes,
            distancia_min,
            distancia_max,
        ):
            return tuple(posicoes)

    raise ValueError(
        "Nao foi possivel gerar posicoes aleatorias para as torres com as "
        f"restricoes distancia_min={distancia_min}m e distancia_max={distancia_max}m."
    )


def _ponto_dentro_mapa(ponto, world_size):
    return 0.0 <= ponto[0] <= world_size[0] and 0.0 <= ponto[1] <= world_size[1]


def gerar_posicoes_torres_tipicas(
    simulation_config,
    *,
    seed,
    distancia_min=None,
    distancia_max=None,
    centro=None,
    jitter_m=None,
):
    distancia_min = (
        DISTANCIA_MIN_TORRES_HANDOVER_M
        if distancia_min is None
        else float(distancia_min)
    )
    distancia_max = (
        DISTANCIA_MAX_TORRES_HANDOVER_M
        if distancia_max is None
        else float(distancia_max)
    )
    if distancia_min <= 0.0 or distancia_max <= distancia_min:
        raise ValueError("Distancias de torres invalidas: use 0 < distancia_min < distancia_max.")

    quantidade = len(simulation_config.torres)
    if quantidade < 2:
        raise ValueError("Topologia tipica requer ao menos 2 torres.")

    rng = random.Random(seed)
    world_size = simulation_config.runtime.world_size
    centro = _centro_torres(simulation_config) if centro is None else centro
    jitter_m = min(40.0, (distancia_max - distancia_min) / 4.0) if jitter_m is None else float(jitter_m)

    for _ in range(5000):
        lado = rng.uniform(distancia_min, distancia_max)
        rotacao = rng.uniform(0.0, 2.0 * np.pi)
        pontos_base = []

        if quantidade == 2:
            pontos_base = [(-lado / 2.0, 0.0), (lado / 2.0, 0.0)]
        else:
            raio = lado / (2.0 * np.sin(np.pi / quantidade))
            for indice in range(quantidade):
                angulo = rotacao + (2.0 * np.pi * indice / quantidade)
                pontos_base.append((raio * np.cos(angulo), raio * np.sin(angulo)))

        posicoes = []
        for x_base, y_base in pontos_base:
            x_jitter = rng.uniform(-jitter_m, jitter_m)
            y_jitter = rng.uniform(-jitter_m, jitter_m)
            x = centro[0] + x_base + x_jitter
            y = centro[1] + y_base + y_jitter
            ponto = (float(round(x)), float(round(y)))
            if not _ponto_dentro_mapa(ponto, world_size):
                break
            posicoes.append(ponto)

        if len(posicoes) == quantidade and _posicoes_respeitam_distancias(
            posicoes,
            distancia_min,
            distancia_max,
        ):
            return tuple(posicoes)

    raise ValueError(
        "Nao foi possivel gerar topologia tipica com as "
        f"restricoes distancia_min={distancia_min}m e distancia_max={distancia_max}m."
    )


def aplicar_posicoes_torres(simulation_config, posicoes):
    torres = tuple(
        replace(torre, posicao=tuple(posicoes[indice]))
        for indice, torre in enumerate(simulation_config.torres)
    )
    return replace(simulation_config, torres=torres)


def configurar_quantidade_torres(simulation_config, quantidade_torres):
    if quantidade_torres is None:
        return simulation_config
    quantidade_torres = int(quantidade_torres)
    if quantidade_torres < 2:
        raise ValueError("quantidade_torres deve ser pelo menos 2.")
    if quantidade_torres > len(simulation_config.torres):
        raise ValueError(
            f"quantidade_torres={quantidade_torres} excede as "
            f"{len(simulation_config.torres)} torres definidas no config."
        )

    ids_validos = set(range(quantidade_torres))
    torres = tuple(
        replace(
            torre,
            id_torre=indice,
            torres_adjacentes=tuple(
                adjacente
                for adjacente in torre.torres_adjacentes
                if adjacente in ids_validos and adjacente != indice
            ),
        )
        for indice, torre in enumerate(simulation_config.torres[:quantidade_torres])
    )
    return replace(simulation_config, torres=torres)


def _formatar_posicoes_torres(posicoes):
    return ";".join(
        f"T{indice}=({posicao[0]:.0f},{posicao[1]:.0f})"
        for indice, posicao in enumerate(posicoes)
    )


def _distancias_torres(posicoes):
    valores = []
    for indice, p0 in enumerate(posicoes):
        for j, p1 in enumerate(posicoes[indice + 1:], start=indice + 1):
            valores.append(f"T{indice}-T{j}={_distancia_pontos(p0, p1):.1f}")
    return ";".join(valores)


def _normalizar_posicoes_topologia(posicoes):
    if not isinstance(posicoes, (list, tuple)):
        raise ValueError("Topologia de torres deve conter uma lista de posicoes.")
    return tuple(
        (float(posicao[0]), float(posicao[1]))
        for posicao in posicoes
    )


def _info_topologia_pregerada(topologia):
    posicoes = _normalizar_posicoes_topologia(topologia["posicoes"])
    topologia_id = topologia.get("topologia_id", topologia.get("id", ""))
    return posicoes, {
        "topologia_id": topologia_id,
        "seed_torres": topologia.get("seed_torres", ""),
        "modelo_topologia": topologia.get("modelo_topologia", ""),
        "posicoes_torres": _formatar_posicoes_torres(posicoes),
        "distancias_torres_m": _distancias_torres(posicoes),
    }


def _gerar_topologias_predefinidas(simulation_config, cenario):
    quantidade_torres = _parse_int(
        _obter(cenario, "quantidade_torres", "numero_torres", "n_torres", padrao=None),
        padrao=None,
    )
    simulation_config = configurar_quantidade_torres(simulation_config, quantidade_torres)

    quantidade = _parse_int(
        _obter(
            cenario,
            "quantidade_topologias",
            "topologias_aleatorias",
            "numero_topologias",
            "n_topologias",
            padrao=None,
        ),
        padrao=None,
    )
    if not quantidade:
        return []

    seed_base = _parse_int(
        _obter(cenario, "seed_torres", "semente_torres", "seed_base", "semente_base", padrao=12345),
        padrao=12345,
    )
    distancia_min = _parse_float(
        _obter(cenario, "distancia_min_torres_m", "torres_distancia_min_m", padrao=None),
        padrao=None,
    )
    distancia_max = _parse_float(
        _obter(cenario, "distancia_max_torres_m", "torres_distancia_max_m", padrao=None),
        padrao=None,
    )
    raio = _parse_float(
        _obter(cenario, "raio_sorteio_torres_m", "torres_raio_sorteio_m", padrao=None),
        padrao=None,
    )
    centro_x = _parse_float(_obter(cenario, "centro_torres_x", padrao=None), padrao=None)
    centro_y = _parse_float(_obter(cenario, "centro_torres_y", padrao=None), padrao=None)
    centro = (centro_x, centro_y) if centro_x is not None and centro_y is not None else None
    jitter_m = _parse_float(
        _obter(cenario, "jitter_topologia_m", "jitter_torres_m", padrao=None),
        padrao=None,
    )
    modelo_topologia = str(
        _obter(
            cenario,
            "modelo_topologia",
            "tipo_topologia",
            "regra_topologia",
            padrao="aleatoria",
        )
    ).strip().lower()

    topologias = []
    for indice in range(1, quantidade + 1):
        seed_topologia = int(seed_base) + indice - 1
        if modelo_topologia in ("tipica", "regular", "triangular", "triangular_regular"):
            posicoes = gerar_posicoes_torres_tipicas(
                simulation_config,
                seed=seed_topologia,
                distancia_min=distancia_min,
                distancia_max=distancia_max,
                centro=centro,
                jitter_m=jitter_m,
            )
        else:
            posicoes = gerar_posicoes_torres_aleatorias(
                simulation_config,
                seed=seed_topologia,
                distancia_min=distancia_min,
                distancia_max=distancia_max,
                centro=centro,
                raio=raio,
            )
        topologias.append(
            {
                "topologia_id": indice,
                "seed_torres": seed_topologia,
                "modelo_topologia": modelo_topologia,
                "posicoes": [list(posicao) for posicao in posicoes],
            }
        )
    return topologias


def _preparar_cenario_json(simulation_config, cenario):
    cenario = dict(cenario)
    if "topologia_torres" in _normalizar_linha_json(cenario):
        return cenario

    topologias = _gerar_topologias_predefinidas(simulation_config, cenario)
    if topologias:
        cenario["topologia_torres"] = topologias
        cenario["torres_aleatorias"] = False
    return cenario


def _linha_usa_torres_aleatorias(linha):
    if not _texto_vazio(
        _obter(
            linha,
            "reposicionar_torres_a_cada_rodadas",
            "mudar_torres_a_cada_rodadas",
            "reposicionar_torres_a_cada",
            "randomizar_torres_a_cada",
            padrao=None,
        )
    ):
        return True

    return bool(
        _parse_bool(
            _obter(
                linha,
                "torres_aleatorias",
                "posicionar_torres_aleatoriamente",
                "randomizar_torres",
                "random_towers",
                padrao=False,
            ),
            padrao=False,
        )
    )


def _configurar_torres_aleatorias_por_linha(simulation_config, linha, rodada, seed_execucao):
    topologia = _obter(linha, "topologia_torres", "topologia", padrao=None)
    if isinstance(topologia, dict):
        posicoes, info = _info_topologia_pregerada(topologia)
        return aplicar_posicoes_torres(simulation_config, posicoes), info

    if not _linha_usa_torres_aleatorias(linha):
        return simulation_config, {}

    intervalo = max(
        1,
        _parse_int(
            _obter(
                linha,
                "reposicionar_torres_a_cada_rodadas",
                "mudar_torres_a_cada_rodadas",
                "reposicionar_torres_a_cada",
                "randomizar_torres_a_cada",
                padrao=1,
            ),
            padrao=1,
        ),
    )
    grupo_topologia = (int(rodada) - 1) // intervalo
    seed_base = _parse_int(
        _obter(linha, "seed_torres", "semente_torres", "seed_base", "semente_base", padrao=12345),
        padrao=12345,
    )
    seed_topologia = int(seed_base) + grupo_topologia if seed_base is not None else seed_execucao

    distancia_min = _parse_float(
        _obter(linha, "distancia_min_torres_m", "torres_distancia_min_m", padrao=None),
        padrao=None,
    )
    distancia_max = _parse_float(
        _obter(linha, "distancia_max_torres_m", "torres_distancia_max_m", padrao=None),
        padrao=None,
    )
    raio = _parse_float(
        _obter(linha, "raio_sorteio_torres_m", "torres_raio_sorteio_m", padrao=None),
        padrao=None,
    )
    centro_x = _parse_float(_obter(linha, "centro_torres_x", padrao=None), padrao=None)
    centro_y = _parse_float(_obter(linha, "centro_torres_y", padrao=None), padrao=None)
    centro = (centro_x, centro_y) if centro_x is not None and centro_y is not None else None

    posicoes = gerar_posicoes_torres_aleatorias(
        simulation_config,
        seed=seed_topologia,
        distancia_min=distancia_min,
        distancia_max=distancia_max,
        centro=centro,
        raio=raio,
    )
    info = {
        "torres_aleatorias": True,
        "seed_torres": seed_topologia,
        "grupo_topologia_torres": grupo_topologia,
        "reposicionar_torres_a_cada_rodadas": intervalo,
        "distancia_min_torres_m": distancia_min or DISTANCIA_MIN_TORRES_HANDOVER_M,
        "distancia_max_torres_m": distancia_max or DISTANCIA_MAX_TORRES_HANDOVER_M,
        "posicoes_torres": _formatar_posicoes_torres(posicoes),
        "distancias_torres_m": _distancias_torres(posicoes),
    }
    return aplicar_posicoes_torres(simulation_config, posicoes), info


def _parse_lista_celula(valor):
    if _texto_vazio(valor):
        return [None]
    texto = str(valor).strip()
    if texto.startswith("[") and texto.endswith("]"):
        texto = texto[1:-1]
    separador = ";" if ";" in texto else ","
    partes = [parte.strip() for parte in texto.split(separador)]
    partes = [parte for parte in partes if parte != ""]
    return partes or [None]


def _expandir_linha_cenario(linha):
    itens = []
    for chave, valor in linha.items():
        chave_norm = _normalizar_nome_coluna(chave)
        valores = _parse_lista_celula(valor)
        itens.append((chave_norm, valores))

    expandidas = [{}]
    for chave, valores in itens:
        novas = []
        for base in expandidas:
            for valor in valores:
                linha_expandida = dict(base)
                linha_expandida[chave] = valor
                novas.append(linha_expandida)
        expandidas = novas
    return expandidas


def _normalizar_linha_json(linha):
    return {
        _normalizar_nome_coluna(chave): valor
        for chave, valor in linha.items()
    }


def _expandir_linha_json(linha):
    itens = []
    for chave, valor in _normalizar_linha_json(linha).items():
        valores = valor if isinstance(valor, list) else [valor]
        if not valores:
            valores = [None]
        itens.append((chave, valores))

    expandidas = [{}]
    for chave, valores in itens:
        novas = []
        for base in expandidas:
            for valor in valores:
                linha_expandida = dict(base)
                linha_expandida[chave] = valor
                novas.append(linha_expandida)
        expandidas = novas
    return expandidas


def _obter(linha, *nomes, padrao=None):
    for nome in nomes:
        nome = _normalizar_nome_coluna(nome)
        if nome in linha and not _texto_vazio(linha[nome]):
            return linha[nome]
    return padrao


def _parse_controle_bool_ou_numero(valor, padrao=None):
    if _texto_vazio(valor):
        return padrao
    if isinstance(valor, bool):
        return None if valor else 0.0
    if isinstance(valor, (int, float)):
        return float(valor)

    texto = str(valor).strip().lower()
    if texto in ("padrao", "padrão", "default", "config"):
        return None
    if texto in ("1", "true", "sim", "s", "yes", "y", "on"):
        return None
    if texto in ("0", "false", "nao", "não", "n", "no", "off"):
        return 0.0
    return float(texto.replace(",", "."))


def construir_configuracao_variada(simulation_config, *, a3_margem=None, ttt_padrao_segundos=None):
    runtime = simulation_config.runtime
    if ttt_padrao_segundos is not None:
        runtime = replace(runtime, ttt_padrao_segundos=float(ttt_padrao_segundos))

    torres = []
    for tower_cfg in simulation_config.torres:
        limiares = tower_cfg.limiares_ho
        if a3_margem is not None:
            limiares = replace(limiares, a3_margem=float(a3_margem))
        torres.append(replace(tower_cfg, limiares_ho=limiares))

    return replace(simulation_config, runtime=runtime, torres=tuple(torres))


def construir_configuracao_fading(simulation_config, *, habilitado):
    fading = replace(
        simulation_config.fading,
        habilitado=bool(habilitado) and simulation_config.fading.sigma_db > 0.0,
    )
    if not fading.habilitado:
        fading = replace(fading, sigma_db=0.0)
    return replace(simulation_config, fading=fading)


def construir_configuracao_fading_sigma(simulation_config, sigma_db):
    sigma_db = float(sigma_db)
    fading = replace(
        simulation_config.fading,
        habilitado=sigma_db > 0.0,
        sigma_db=sigma_db,
    )
    return replace(simulation_config, fading=fading)


def construir_configuracao_velocidade_ue(simulation_config, velocidade_ue):
    velocidade_ue = float(velocidade_ue)
    usuarios = tuple(
        replace(usuario, velocidade=velocidade_ue)
        for usuario in simulation_config.usuarios
    )
    return replace(simulation_config, usuarios=usuarios)


def construir_configuracao_por_linha(simulation_config, linha):
    quantidade_torres = _parse_int(
        _obter(linha, "quantidade_torres", "numero_torres", "n_torres", padrao=None),
        padrao=None,
    )
    sigma_db = _parse_float(_obter(linha, "sigma_db", "sigma", padrao=None), padrao=None)
    tau_s = _parse_float(
        _obter(linha, "tau_s", "tau", "desvanecimento", "fading_tau_s", "tempo_correlacao_s", padrao=None),
        padrao=None,
    )
    tempo_estabilidade_s = _parse_float(
        _obter(
            linha,
            "tempo_estabilidade_s",
            "estabilidade_s",
            "fading_estabilidade_s",
            "hold_s",
            "sample_hold_s",
            padrao=None,
        ),
        padrao=None,
    )
    fading_habilitado = _parse_bool(_obter(linha, "fading", "fading_habilitado", padrao=None), padrao=None)
    histerese_valor = _obter(linha, "histerese", padrao=None)
    ttt_valor = _obter(linha, "ttt", "ttt_habilitado", padrao=None)
    a3_margem = _parse_float(_obter(linha, "a3_margem_db", "a3", padrao=None), padrao=None)
    ttt_s = _parse_float(_obter(linha, "ttt_s", "ttt_padrao_segundos", padrao=None), padrao=None)
    duracao_s = _parse_float(_obter(linha, "duracao_s", "duracao_segundos", padrao=None), padrao=None)
    delta_t_s = _parse_float(
        _obter(linha, "delta_t_s", "granularidade_tempo_s", "granularidade_s", "passo_tempo_s", padrao=None),
        padrao=None,
    )
    velocidade_ue = _parse_float(
        _obter(
            linha,
            "velocidade_ue",
            "velocidade_ue_ms",
            "ue_velocidade",
            "ue_velocidade_ms",
            "velocidade",
            padrao=None,
        ),
        padrao=None,
    )

    if quantidade_torres is not None:
        simulation_config = configurar_quantidade_torres(simulation_config, quantidade_torres)

    if sigma_db is not None:
        simulation_config = construir_configuracao_fading_sigma(simulation_config, sigma_db)

    if velocidade_ue is not None:
        simulation_config = construir_configuracao_velocidade_ue(simulation_config, velocidade_ue)

    fading = simulation_config.fading
    if tau_s is not None:
        fading = replace(fading, tempo_correlacao_s=tau_s)
    if tempo_estabilidade_s is not None:
        fading = replace(fading, tempo_estabilidade_s=tempo_estabilidade_s)
    if fading_habilitado is not None:
        fading = replace(
            fading,
            habilitado=bool(fading_habilitado) and fading.sigma_db > 0.0,
        )
        if not fading.habilitado:
            fading = replace(fading, sigma_db=0.0)
    simulation_config = replace(simulation_config, fading=fading)

    histerese_override = _parse_controle_bool_ou_numero(histerese_valor, padrao=None)
    ttt_override = _parse_controle_bool_ou_numero(ttt_valor, padrao=None)
    if histerese_override is not None and a3_margem is None:
        a3_margem = histerese_override
    if ttt_override is not None and ttt_s is None:
        ttt_s = ttt_override

    if a3_margem is not None or ttt_s is not None:
        simulation_config = construir_configuracao_variada(
            simulation_config,
            a3_margem=a3_margem,
            ttt_padrao_segundos=ttt_s,
        )

    if duracao_s is not None or delta_t_s is not None:
        simulation_config = replace(
            simulation_config,
            execucao=replace(
                simulation_config.execucao,
                duracao_total_segundos=(
                    duracao_s
                    if duracao_s is not None
                    else simulation_config.execucao.duracao_total_segundos
                ),
                delta_t_segundos=(
                    delta_t_s
                    if delta_t_s is not None
                    else simulation_config.execucao.delta_t_segundos
                ),
            ),
        )

    return simulation_config


def _rodadas_para_taxa(resultado):
    if "duplas_processadas" in resultado:
        return resultado.get("duplas_processadas", 0)
    if resultado.get("destinos_gerados", 0):
        return resultado.get("destinos_gerados", 0)
    if resultado.get("passos_executados", 0):
        return resultado.get("passos_executados", 0)
    duracao = resultado.get("duracao_s", 0.0)
    delta_t = resultado.get("delta_t_s", 0.0)
    return int(round(duracao / delta_t)) if duracao > 0.0 and delta_t > 0.0 else 0


def normalizar_resultado_tabela(resultado, linha, indice_cenario, modo_execucao):
    saida = dict(linha)
    saida.update(resultado)
    saida["indice_cenario"] = indice_cenario
    saida["modo_execucao"] = modo_execucao

    handovers = resultado.get("handovers")
    if handovers is None:
        handovers = resultado.get("handovers_esperados", resultado.get("handovers_totais", 0))

    ping_pongs = resultado.get("ping_pongs")
    if "ping_pongs_esperados" in resultado:
        ping_pongs = resultado["ping_pongs_esperados"]

    rodadas = _rodadas_para_taxa(resultado)
    saida["handovers_resultado"] = handovers
    saida["ping_pongs_resultado"] = ping_pongs
    saida["handovers_totais"] = handovers
    saida["ping_pongs_totais"] = ping_pongs

    if "fading_sigma_db" in resultado:
        saida["sigma_db"] = resultado["fading_sigma_db"]
    if "fading_tau_s" in resultado:
        saida["tau_s"] = resultado["fading_tau_s"]
    if "fading_tempo_estabilidade_s" in resultado:
        saida["tempo_estabilidade_s"] = resultado["fading_tempo_estabilidade_s"]
    if "a3_margem_dB" in resultado:
        saida["histerese_db"] = resultado["a3_margem_dB"]
    if "ttt_padrao_segundos" in resultado:
        saida["ttt_s"] = resultado["ttt_padrao_segundos"]
    if _texto_vazio(saida.get("quantidade_torres")) and resultado.get("posicoes_torres"):
        saida["quantidade_torres"] = len(str(resultado["posicoes_torres"]).split(";"))
    return saida


COLUNAS_JSON_CENARIOS = [
    "cenario",
    "sigma_db",
    "tempo_estabilidade_s",
    "delta_t_s",
    "velocidade_ue_ms",
    "quantidade_torres",
    "histerese_db",
    "ttt_s",
    "topologia_id",
    "modelo_topologia",
    "rodadas",
    "handovers_totais",
    "ping_pongs_totais",
    "falhas_ttt",
    "quedas_ttt",
]


def salvar_json_cenarios_csv(resultados, caminho):
    salvar_csv(_linhas_json_cenarios_csv(resultados), caminho, campos=COLUNAS_JSON_CENARIOS)


def _linhas_json_cenarios_csv(resultados):
    return [
        {
            coluna: resultado.get(coluna, "")
            for coluna in COLUNAS_JSON_CENARIOS
        }
        for resultado in resultados
    ]


def _chave_checkpoint_json(linha):
    return tuple(str(linha.get(coluna, "")) for coluna in COLUNAS_JSON_CENARIOS[:-2])


def _carregar_checkpoints_json(caminho):
    if not os.path.exists(caminho):
        return set()
    with open(caminho, encoding="utf-8", newline="") as arquivo:
        leitor = csv.DictReader(arquivo)
        return {
            _chave_checkpoint_json(linha)
            for linha in leitor
        }


def _chave_estado_json(linha):
    return json.dumps(linha, sort_keys=True, ensure_ascii=False, default=str)


def _carregar_estado_checkpoint(caminho):
    if not os.path.exists(caminho):
        return set()
    with open(caminho, encoding="utf-8") as arquivo:
        return {linha.strip() for linha in arquivo if linha.strip()}


def _anexar_estado_checkpoint(caminho, chave):
    with open(caminho, "a", encoding="utf-8") as arquivo:
        arquivo.write(chave + "\n")


COLUNAS_RESUMO_JSON = [
    "cenario",
    "sigma_db",
    "tempo_estabilidade_s",
    "delta_t_s",
    "velocidade_ue_ms",
    "quantidade_torres",
    "histerese_db",
    "ttt_s",
    "topologia_id",
    "modelo_topologia",
    "rodadas",
]

METRICAS_RESUMO_JSON = [
    "handovers_totais",
    "ping_pongs_totais",
    "falhas_ttt",
    "quedas_ttt",
]


def salvar_resumo_json_cenarios_csv(resultados, caminho):
    if not resultados:
        return

    colunas_grupo = [
        coluna
        for coluna in COLUNAS_RESUMO_JSON
        if any(coluna in resultado for resultado in resultados)
    ]
    grupos = {}
    for resultado in resultados:
        chave = tuple(resultado.get(coluna) for coluna in colunas_grupo)
        grupos.setdefault(chave, []).append(resultado)

    linhas = []
    for chave, itens in grupos.items():
        linha = {
            coluna: valor
            for coluna, valor in zip(colunas_grupo, chave)
        }
        seeds = [
            item.get("seed_execucao")
            for item in itens
            if item.get("seed_execucao") is not None
        ]
        linha["repeticoes_resultado"] = len(itens)
        if seeds:
            linha["seed_inicial"] = min(seeds)
            linha["seed_final"] = max(seeds)

        for metrica in METRICAS_RESUMO_JSON:
            valores = [
                float(item[metrica])
                for item in itens
                if not _texto_vazio(item.get(metrica))
            ]
            if not valores:
                continue
            linha[f"{metrica}_media"] = statistics.mean(valores)
            linha[f"{metrica}_desvio"] = statistics.stdev(valores) if len(valores) > 1 else 0.0
        linhas.append(linha)

    salvar_csv(linhas, caminho)


def _tem_grupos_repetidos_para_resumo(resultados):
    if not resultados:
        return False
    colunas_grupo = [
        coluna
        for coluna in COLUNAS_RESUMO_JSON
        if any(coluna in resultado for resultado in resultados)
    ]
    vistos = set()
    for resultado in resultados:
        chave = tuple(resultado.get(coluna) for coluna in colunas_grupo)
        if chave in vistos:
            return True
        vistos.add(chave)
    return False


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


def criar_usuarios(n_usuarios, simulation_config, torres, bbox, modelo_mobilidade="rwp_2d"):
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
            fading_config=simulation_config.fading,
            delta_t_s=simulation_config.execucao.delta_t_segundos,
        )
        usuarios.append(ue)
    return usuarios


def definir_limites(torres):
    return BoundingBox(torres)


def _configurar_posicao_usuario_principal(simulation_config, posicao):
    usuario = replace(
        simulation_config.usuario_principal,
        posicao_inicial=_quantizar_ponto_metro(posicao[0], posicao[1]),
    )
    usuarios = (usuario,) + tuple(simulation_config.usuarios[1:])
    return replace(simulation_config, usuarios=usuarios)


def montar_engine(
    simulation_config,
    modelo_mobilidade="rwp_2d",
    limite_duplas_destino=None,
    posicao_inicial_ue=None,
):
    torres = inicializar_componentes(simulation_config)
    bbox = definir_limites(torres)
    if modelo_mobilidade == "estatico" and posicao_inicial_ue is None:
        posicao_inicial_ue = (
            (bbox.x_min + bbox.x_max) / 2.0,
            (bbox.y_min + bbox.y_max) / 2.0,
        )
    if posicao_inicial_ue is not None:
        simulation_config = _configurar_posicao_usuario_principal(simulation_config, posicao_inicial_ue)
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


def configurar_fading_por_args(simulation_config, args):
    fading = simulation_config.fading
    if args.fading_sigma_db is not None:
        fading = replace(
            fading,
            habilitado=float(args.fading_sigma_db) > 0.0,
            sigma_db=float(args.fading_sigma_db),
        )
    if args.fading_seed is not None:
        fading = replace(fading, seed=int(args.fading_seed))
    if args.fading_tau_s is not None:
        fading = replace(fading, tempo_correlacao_s=float(args.fading_tau_s))
    if args.sem_fading:
        fading = replace(fading, habilitado=False, sigma_db=0.0)
    return replace(simulation_config, fading=fading)


def configurar_duracao_por_args(simulation_config, args):
    if args.duracao_segundos is None:
        return simulation_config
    execucao = replace(
        simulation_config.execucao,
        duracao_total_segundos=float(args.duracao_segundos),
    )
    return replace(simulation_config, execucao=execucao)


def calcular_ponto_medio_primeiras_torres(simulation_config):
    if len(simulation_config.torres) < 2:
        raise ValueError("O modo linear parado requer ao menos duas torres.")
    t0 = simulation_config.torres[0].posicao
    t1 = simulation_config.torres[1].posicao
    return _quantizar_ponto_metro(
        (t0[0] + t1[0]) / 2.0,
        (t0[1] + t1[1]) / 2.0,
    )


def calcular_ponto_perto_borda_a3(simulation_config, offset_db=1.0):
    """Retorna um ponto parado quase na borda A3 T0 -> T1.

    O alvo e ficar um pouco antes da borda: delta_base ~= margem_A3 - offset.
    Assim, sem fading o handover tende a nao ocorrer; com sigma maior, a
    condicao A3 passa a ser cruzada mais vezes.
    """
    torres = inicializar_componentes(simulation_config)
    if len(torres) < 2:
        raise ValueError("O modo de borda estatica requer ao menos duas torres.")

    origem = torres[0]
    destino = torres[1]
    p0 = origem.posicao
    p1 = destino.posicao
    margem = origem.margem_A3
    alvo_delta = margem - float(offset_db)

    def ponto_em(fracao):
        return (
            p0[0] + ((p1[0] - p0[0]) * fracao),
            p0[1] + ((p1[1] - p0[1]) * fracao),
        )

    def delta_base(fracao):
        ponto = ponto_em(fracao)
        return destino.calcular_sinal_recebido(ponto) - origem.calcular_sinal_recebido(ponto)

    baixo = 0.0
    alto = 1.0
    delta_baixo = delta_base(baixo)
    delta_alto = delta_base(alto)
    if not (min(delta_baixo, delta_alto) <= alvo_delta <= max(delta_baixo, delta_alto)):
        fracao = 0.5
    else:
        for _ in range(80):
            meio = (baixo + alto) / 2.0
            if delta_base(meio) < alvo_delta:
                baixo = meio
            else:
                alto = meio
        fracao = (baixo + alto) / 2.0

    ponto = _quantizar_ponto_metro(*ponto_em(fracao))
    delta_no_ponto = destino.calcular_sinal_recebido(ponto) - origem.calcular_sinal_recebido(ponto)
    return {
        "posicao": ponto,
        "delta_base_db": delta_no_ponto,
        "alvo_delta_db": alvo_delta,
        "offset_db": float(offset_db),
        "margem_a3_db": margem,
    }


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


def _quantizar_ponto_metro(x, y):
    return float(round(x)), float(round(y))


def _parse_posicao_estatica(texto):
    if texto is None:
        return None
    valor = texto.strip()
    if valor.startswith("[") and valor.endswith("]"):
        valor = valor[1:-1]
    partes = valor.split(",", 1)
    if len(partes) != 2:
        raise argparse.ArgumentTypeError("Use o formato x,y ou [x,y].")
    try:
        x = float(partes[0].strip().replace(",", "."))
        y = float(partes[1].strip().replace(",", "."))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Coordenada estatica invalida.") from exc
    return _quantizar_ponto_metro(x, y)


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
        x, y = _quantizar_ponto_metro(x, y)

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


def rodar_simulacao_console_automatica(simulation_config, modelo_mobilidade, posicao_inicial_ue=None):
    engine = montar_engine(
        simulation_config,
        modelo_mobilidade=modelo_mobilidade,
        limite_duplas_destino=None,
        posicao_inicial_ue=posicao_inicial_ue,
    )
    engine.debug_mode = False
    rodar_simulacao_pura(engine, exibir_contador_destinos=False)


def salvar_relatorio_simulacao_tradicional_csv(resultados, caminho):
    if not resultados:
        return

    linhas = []
    for resultado in resultados:
        linha = dict(resultado)
        if "posicao_ue" in linha:
            linha["posicao_ue_x"] = linha["posicao_ue"][0]
            linha["posicao_ue_y"] = linha["posicao_ue"][1]
            del linha["posicao_ue"]
        duracao = linha.get("duracao_s", 0.0)
        linha["taxa_handovers_s"] = linha.get("handovers", 0) / duracao if duracao > 0.0 else 0.0
        linha["taxa_ping_pongs_s"] = linha.get("ping_pongs", 0) / duracao if duracao > 0.0 else 0.0
        linhas.append(linha)
    salvar_csv(linhas, caminho)


def executar_rodada_simulacao_tradicional(
    simulation_config,
    *,
    modelo_mobilidade,
    configuracao_nome,
    rodada=1,
    total_rodadas=1,
    posicao_inicial_ue=None,
    limite_destinos=None,
    log_intervalo_passos=10000,
):
    engine = montar_engine(
        simulation_config,
        modelo_mobilidade=modelo_mobilidade,
        limite_duplas_destino=None,
        posicao_inicial_ue=posicao_inicial_ue,
    )
    engine.debug_mode = False
    engine.imprimir_resumo_final = False

    passos_executados = 0
    if limite_destinos is None:
        rodar_simulacao_pura(engine, exibir_contador_destinos=False)
        passos_executados = int(round(engine.tempo / engine.delta_t)) if engine.delta_t > 0.0 else 0
    else:
        limite_destinos = max(0, int(limite_destinos))
        ue = next((usuario for usuario in engine.usuarios if usuario.id_usuario == 1), engine.usuarios[0])
        ultimo_total_destinos = ue.quantidade_novos_destinos
        log_intervalo_passos = max(0, int(log_intervalo_passos))
        if log_intervalo_passos > 0:
            print(
                f"    progresso rodada={rodada}/{total_rodadas} "
                f"destinos={ue.quantidade_novos_destinos}/{limite_destinos}"
            )
        while ue.quantidade_novos_destinos < limite_destinos:
            engine.step(foco_id=1)
            passos_executados += 1
            deve_logar_por_passo = (
                log_intervalo_passos > 0
                and passos_executados % log_intervalo_passos == 0
            )
            deve_logar_por_destino = (
                log_intervalo_passos > 0
                and ue.quantidade_novos_destinos != ultimo_total_destinos
            )
            if deve_logar_por_passo or deve_logar_por_destino:
                print(
                    f"    progresso rodada={rodada}/{total_rodadas} "
                    f"destinos={ue.quantidade_novos_destinos}/{limite_destinos}"
                )
                ultimo_total_destinos = ue.quantidade_novos_destinos

    ue = next((usuario for usuario in engine.usuarios if usuario.id_usuario == 1), engine.usuarios[0])
    return {
        "configuracao": configuracao_nome,
        "rodada": rodada,
        "modelo_mobilidade": modelo_mobilidade,
        "duracao_s": engine.tempo,
        "passos_executados": passos_executados,
        "delta_t_s": simulation_config.execucao.delta_t_segundos,
        "velocidade_ue_ms": simulation_config.usuario_principal.velocidade,
        "handovers": engine.dados_handover.sucessos,
        "ping_pongs": engine.dados_handover.ping_pongs,
        "quedas_ttt": engine.dados_handover.quedas_ttt,
        "falhas_ttt": engine.dados_handover.falhas_ttt,
        "destinos_gerados": ue.quantidade_novos_destinos,
        "celula_final": ue.ligado_a_celula,
        "ttt_padrao_segundos": simulation_config.runtime.ttt_padrao_segundos,
        "a3_margem_dB": simulation_config.torres[0].limiares_ho.a3_margem,
        "fading_habilitado": simulation_config.fading.habilitado,
        "fading_sigma_db": simulation_config.fading.sigma_db,
        "fading_tau_s": simulation_config.fading.tempo_correlacao_s,
        "fading_tempo_estabilidade_s": simulation_config.fading.tempo_estabilidade_s,
    }


def rodar_simulacao_tradicional(
    simulation_config,
    *,
    modelo_mobilidade,
    repeticoes=1,
    posicao_inicial_ue=None,
    limite_destinos=None,
    log_intervalo_passos=10000,
):
    if modelo_mobilidade == "manual":
        raise ValueError("A simulacao tradicional automatica nao usa mobilidade manual.")
    if modelo_mobilidade == "estatico" and limite_destinos is not None:
        raise ValueError("O modo estatico nao escolhe novos destinos; use --duracao-segundos.")

    repeticoes = max(1, int(repeticoes))
    limite_destinos = None if limite_destinos is None else max(0, int(limite_destinos))
    criterio_parada = (
        f"destinos={limite_destinos}"
        if limite_destinos is not None
        else f"duracao={simulation_config.execucao.duracao_total_segundos}s"
    )
    resultados = []
    print(
        "Executando simulacao tradicional passo a passo | "
        f"mobilidade={modelo_mobilidade} | "
        f"repeticoes={repeticoes} | "
        f"{criterio_parada} | "
        f"delta_t={simulation_config.execucao.delta_t_segundos}s | "
        f"fading={simulation_config.fading.habilitado} | "
        f"sigma={simulation_config.fading.sigma_db}dB | "
        f"tau={simulation_config.fading.tempo_correlacao_s}s | "
        f"a3={simulation_config.torres[0].limiares_ho.a3_margem}dB | "
        f"ttt={simulation_config.runtime.ttt_padrao_segundos}s"
    )

    for rodada in range(1, repeticoes + 1):
        resultado = executar_rodada_simulacao_tradicional(
            simulation_config,
            modelo_mobilidade=modelo_mobilidade,
            configuracao_nome=f"tradicional_{modelo_mobilidade}",
            rodada=rodada,
            total_rodadas=repeticoes,
            posicao_inicial_ue=posicao_inicial_ue,
            limite_destinos=limite_destinos,
            log_intervalo_passos=log_intervalo_passos,
        )
        resultados.append(resultado)
        print(
            f"  rodada={rodada}/{repeticoes} "
            f"destinos={resultado['destinos_gerados']} "
            f"passos={resultado['passos_executados']} "
            f"tempo={resultado['duracao_s']:.6f}s "
            f"handovers={resultado['handovers']} "
            f"ping_pongs={resultado['ping_pongs']} "
            f"quedas_ttt={resultado['quedas_ttt']} "
            f"falhas_ttt={resultado['falhas_ttt']}"
        )

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    salvar_relatorio_simulacao_tradicional_csv(
        resultados,
        caminho_resultado(
            "tradicional",
            f"resultado_simulacao_tradicional_{modelo_mobilidade}_{timestamp}.csv",
        ),
    )
    return resultados


def salvar_relatorio_ping_pongs_csv(resultados_rodadas, caminho):
    if not resultados_rodadas:
        return

    linhas = []
    for resultado in resultados_rodadas:
        linha = dict(resultado)
        linha["handovers_resultado"] = resultado.get("handovers_esperados", resultado.get("handovers_totais", 0))
        linha["ping_pongs_resultado"] = resultado.get("ping_pongs_esperados", resultado.get("ping_pongs", 0))
        linha["percentual_ping_pong"] = resultado.get("probabilidade_ping_pong_empirica", 0.0) * 100.0
        linhas.append(linha)
    salvar_csv(linhas, caminho)


def salvar_relatorio_linear_parado_fading_csv(resultados, simulation_config, posicao_estatica, caminho):
    if not resultados:
        return

    duracao = simulation_config.execucao.duracao_total_segundos
    linhas = []
    for resultado in resultados:
        linha = dict(resultado)
        linha.update(
            {
                "duracao_s": duracao,
                "delta_t_s": simulation_config.execucao.delta_t_segundos,
                "posicao_ue_x": posicao_estatica[0],
                "posicao_ue_y": posicao_estatica[1],
                "fading_habilitado": simulation_config.fading.habilitado,
                "fading_sigma_db": simulation_config.fading.sigma_db,
                "fading_tau_s": simulation_config.fading.tempo_correlacao_s,
                "fading_tempo_estabilidade_s": simulation_config.fading.tempo_estabilidade_s,
                "fading_seed": simulation_config.fading.seed,
                "tempo_critico_ping_pong_s": simulation_config.runtime.tempo_critico_ping_pong_segundos,
                "taxa_handovers_s": resultado["handovers"] / duracao if duracao > 0.0 else 0.0,
                "taxa_ping_pongs_s": resultado["ping_pongs"] / duracao if duracao > 0.0 else 0.0,
            }
        )
        linhas.append(linha)
    salvar_csv(linhas, caminho)


def salvar_relatorio_temporal_fading_csv(resultados, caminho):
    if not resultados:
        return

    linhas = []
    for resultado in resultados:
        linha = dict(resultado)
        duracao = linha.get("duracao_s", 0.0)
        linha["taxa_handovers_s"] = linha.get("handovers", 0) / duracao if duracao > 0.0 else 0.0
        linha["taxa_ping_pongs_s"] = linha.get("ping_pongs", 0) / duracao if duracao > 0.0 else 0.0
        linhas.append(linha)
    salvar_csv(linhas, caminho)


def executar_rodada_monte_carlo(args):
    (
        simulation_base,
        modelo_mobilidade,
        limite_duplas_destino,
        rodada,
        total_rodadas,
        configuracao_nome,
    ) = args
    if modelo_mobilidade in ("manual", "estatico"):
        raise ValueError("A validacao Monte Carlo simplificada requer um modo automatico de mobilidade.")

    simulador = MonteCarlo(
        simulation_config=simulation_base,
        quantidade_duplas=limite_duplas_destino,
        rodada_atual=rodada,
        total_rodadas=total_rodadas,
        seed=rodada,
        modelo_mobilidade=modelo_mobilidade,
    )
    simulation_config_mc = simulador.simulation_config
    resultado = simulador.executar()
    resultado.update(
        {
            "configuracao": configuracao_nome,
            "modelo_mobilidade": modelo_mobilidade,
            "ttt_padrao_segundos": simulation_config_mc.runtime.ttt_padrao_segundos,
            "tempo_critico_ping_pong_s": simulation_config_mc.runtime.tempo_critico_ping_pong_segundos,
            "limiar_critico_conexao_dBm": simulation_config_mc.runtime.limiar_critico_conexao,
            "velocidade_ue_ms": simulation_config_mc.usuario_principal.velocidade,
            "a3_margem_dB": simulation_config_mc.torres[0].limiares_ho.a3_margem,
            "fading_habilitado": simulation_config_mc.fading.habilitado,
            "fading_sigma_db": simulation_config_mc.fading.sigma_db,
            "fading_tau_s": simulation_config_mc.fading.tempo_correlacao_s,
            "fading_tempo_estabilidade_s": simulation_config_mc.fading.tempo_estabilidade_s,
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


def rodar_monte_carlo(project_config, modelo_mobilidade="rwp_2d", limite_duplas_destino=None, workers=None):
    simulation_base = project_config.simulacao_base
    if not isinstance(limite_duplas_destino, int) or limite_duplas_destino <= 0:
        raise ValueError("Monte Carlo simplificado requer --limite-duplas-destino com valor positivo.")
    if modelo_mobilidade in ("manual", "estatico"):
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
        (
            simulation_base,
            modelo_mobilidade,
            limite_duplas_destino,
            rodada,
            total_rodadas,
            "config_geral_torres",
        )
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

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    if resultados_rodadas:
        sufixo_modelo = "linear" if modelo_mobilidade == "rwp_linear" else "2d_bbox"
        salvar_relatorio_ping_pongs_csv(
            resultados_rodadas,
            caminho_resultado(
                "monte_carlo",
                f"resultado_ping_pong_monte_carlo_{sufixo_modelo}_{timestamp}.csv",
            ),
        )


def rodar_matriz_monte_carlo(simulation_base, limite_duplas_destino=None, workers=None):
    if not isinstance(limite_duplas_destino, int) or limite_duplas_destino <= 0:
        raise ValueError("A matriz Monte Carlo requer --limite-duplas-destino com valor positivo.")

    cenarios = []
    for nome_modelo, mobilidade in (("linear", "rwp_linear"), ("2d", "rwp_2d")):
        for nome_fading, fading_habilitado in (("sem_fading", False), ("com_fading", True)):
            cfg_fading = construir_configuracao_fading(
                simulation_base,
                habilitado=fading_habilitado,
            )
            cenarios.append(
                (
                    f"{nome_modelo}_{nome_fading}_com_histerese_ttt",
                    mobilidade,
                    cfg_fading,
                )
            )
            cenarios.append(
                (
                    f"{nome_modelo}_{nome_fading}_sem_histerese_ttt",
                    mobilidade,
                    construir_configuracao_variada(
                        cfg_fading,
                        a3_margem=0.0,
                        ttt_padrao_segundos=0.0,
                    ),
                )
            )

    total_rodadas = RODADAS_VALIDACAO_MONTE_CARLO
    workers = workers or WORKERS_MONTE_CARLO_PADRAO
    workers = max(1, min(int(workers), len(cenarios) * total_rodadas))

    print(
        "Executando matriz Monte Carlo 2x2x2 com a mesma quantidade de duplas por rodada: "
        f"{limite_duplas_destino}."
    )
    for nome, mobilidade, cfg in cenarios:
        print(
            f"  {nome}: mobilidade={mobilidade}  "
            f"fading={cfg.fading.habilitado}  "
            f"sigma={cfg.fading.sigma_db}dB  "
            f"a3={cfg.torres[0].limiares_ho.a3_margem}dB  "
            f"ttt={cfg.runtime.ttt_padrao_segundos}s"
        )

    tarefas = []
    for nome, mobilidade, cfg in cenarios:
        for rodada in range(1, total_rodadas + 1):
            tarefas.append(
                (
                    cfg,
                    mobilidade,
                    limite_duplas_destino,
                    rodada,
                    total_rodadas,
                    nome,
                )
            )

    resultados_por_configuracao = {}
    with ProcessPoolExecutor(max_workers=workers) as executor:
        futuros = {
            executor.submit(executar_rodada_monte_carlo, tarefa): (tarefa[5], tarefa[3])
            for tarefa in tarefas
        }
        for futuro in as_completed(futuros):
            resultado = futuro.result()
            chave = resultado["configuracao"]
            resultados_por_configuracao.setdefault(chave, {})[resultado["rodada"]] = resultado
            imprimir_resultado_rodada(resultado, total_rodadas)

    resultados_rodadas = []
    for nome, _, _ in cenarios:
        resultados_rodadas.extend(
            resultados_por_configuracao[nome][rodada]
            for rodada in sorted(resultados_por_configuracao.get(nome, {}))
        )

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    salvar_relatorio_ping_pongs_csv(
        resultados_rodadas,
        caminho_resultado(
            "matriz_monte_carlo",
            f"resultado_ping_pong_matriz_2x2x2_{timestamp}.csv",
        ),
    )


def rodar_varredura_sigma_fading_2d(simulation_base, limite_duplas_destino=None, workers=None):
    if not isinstance(limite_duplas_destino, int) or limite_duplas_destino <= 0:
        raise ValueError("A varredura de sigma requer --limite-duplas-destino com valor positivo.")

    sigmas = tuple(simulation_base.fading.sigmas_db)
    if not sigmas:
        raise ValueError("A varredura de sigma requer a lista fading.sigmas_db no config.json.")

    cenarios = []
    for sigma in sigmas:
        cfg_sigma = construir_configuracao_fading_sigma(simulation_base, sigma)
        sufixo_sigma = f"sigma_{sigma:g}db".replace(".", "p")
        cenarios.append(
            (
                f"2d_com_fading_{sufixo_sigma}_com_histerese_ttt",
                "rwp_2d",
                cfg_sigma,
            )
        )
        cenarios.append(
            (
                f"2d_com_fading_{sufixo_sigma}_sem_histerese_ttt",
                "rwp_2d",
                construir_configuracao_variada(
                    cfg_sigma,
                    a3_margem=0.0,
                    ttt_padrao_segundos=0.0,
                ),
            )
        )

    total_rodadas = RODADAS_VALIDACAO_MONTE_CARLO
    workers = workers or WORKERS_MONTE_CARLO_PADRAO
    workers = max(1, min(int(workers), len(cenarios) * total_rodadas))

    print(
        "Executando varredura 2D de sigma do fading com a mesma quantidade de duplas por rodada: "
        f"{limite_duplas_destino}."
    )
    print("Sigmas configurados: " + ", ".join(f"{sigma:g}dB" for sigma in sigmas))
    for nome, mobilidade, cfg in cenarios:
        print(
            f"  {nome}: mobilidade={mobilidade}  "
            f"fading={cfg.fading.habilitado}  "
            f"sigma={cfg.fading.sigma_db}dB  "
            f"tau={cfg.fading.tempo_correlacao_s}s  "
            f"a3={cfg.torres[0].limiares_ho.a3_margem}dB  "
            f"ttt={cfg.runtime.ttt_padrao_segundos}s"
        )

    tarefas = []
    for nome, mobilidade, cfg in cenarios:
        for rodada in range(1, total_rodadas + 1):
            tarefas.append(
                (
                    cfg,
                    mobilidade,
                    limite_duplas_destino,
                    rodada,
                    total_rodadas,
                    nome,
                )
            )

    resultados_por_configuracao = {}
    with ProcessPoolExecutor(max_workers=workers) as executor:
        futuros = {
            executor.submit(executar_rodada_monte_carlo, tarefa): (tarefa[5], tarefa[3])
            for tarefa in tarefas
        }
        for futuro in as_completed(futuros):
            resultado = futuro.result()
            chave = resultado["configuracao"]
            resultados_por_configuracao.setdefault(chave, {})[resultado["rodada"]] = resultado
            imprimir_resultado_rodada(resultado, total_rodadas)

    resultados_rodadas = []
    for nome, _, _ in cenarios:
        resultados_rodadas.extend(
            resultados_por_configuracao[nome][rodada]
            for rodada in sorted(resultados_por_configuracao.get(nome, {}))
        )

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    salvar_relatorio_ping_pongs_csv(
        resultados_rodadas,
        caminho_resultado(
            "varredura_sigma_2d",
            f"resultado_ping_pong_varredura_sigma_2d_{timestamp}.csv",
        ),
    )


def executar_temporal_fading(
    simulation_config,
    *,
    configuracao_nome,
    modo_trajetoria="2d_config",
    rodada=1,
    seed=None,
    posicao_estatica=None,
):
    simulador = TemporalFadingSimulator(
        simulation_config,
        modo_trajetoria=modo_trajetoria,
        seed=seed,
        posicao_estatica=posicao_estatica,
    )
    resultado = simulador.executar()
    resultado.update(
        {
            "configuracao": configuracao_nome,
            "rodada": rodada,
            "ttt_padrao_segundos": simulation_config.runtime.ttt_padrao_segundos,
            "a3_margem_dB": simulation_config.torres[0].limiares_ho.a3_margem,
            "fading_habilitado": simulation_config.fading.habilitado,
            "fading_sigma_db": simulation_config.fading.sigma_db,
            "fading_tau_s": simulation_config.fading.tempo_correlacao_s,
            "fading_tempo_estabilidade_s": simulation_config.fading.tempo_estabilidade_s,
            "velocidade_ue_ms": simulation_config.usuario_principal.velocidade,
        }
    )
    return resultado


def rodar_temporal_fading(
    simulation_config,
    *,
    modo_trajetoria="2d_config",
    repeticoes=1,
    posicao_estatica=None,
):
    repeticoes = max(1, int(repeticoes))
    resultados = []
    print(
        "Executando simulador temporal barato com fading | "
        f"trajetoria={modo_trajetoria} | "
        f"repeticoes={repeticoes} | "
        f"duracao={simulation_config.execucao.duracao_total_segundos}s | "
        f"delta_t={simulation_config.execucao.delta_t_segundos}s | "
        f"sigma={simulation_config.fading.sigma_db}dB | "
        f"tau={simulation_config.fading.tempo_correlacao_s}s | "
        f"a3={simulation_config.torres[0].limiares_ho.a3_margem}dB | "
        f"ttt={simulation_config.runtime.ttt_padrao_segundos}s"
    )

    for rodada in range(1, repeticoes + 1):
        resultado = executar_temporal_fading(
            simulation_config,
            configuracao_nome=f"temporal_{modo_trajetoria}",
            modo_trajetoria=modo_trajetoria,
            rodada=rodada,
            seed=simulation_config.fading.seed if simulation_config.fading.seed is not None else rodada,
            posicao_estatica=posicao_estatica,
        )
        resultados.append(resultado)
        print(
            f"  rodada={rodada}/{repeticoes} "
            f"handovers={resultado['handovers']} "
            f"ping_pongs={resultado['ping_pongs']} "
            f"falhas_ttt={resultado['falhas_ttt']}"
        )

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    salvar_relatorio_temporal_fading_csv(
        resultados,
        caminho_resultado(
            "temporal_fading",
            f"resultado_temporal_fading_{timestamp}.csv",
        ),
    )
    return resultados


def rodar_varredura_sigma_temporal(
    simulation_base,
    *,
    modo_trajetoria="2d_config",
    repeticoes=1,
    posicao_estatica=None,
):
    sigmas = tuple(simulation_base.fading.sigmas_db)
    if not sigmas:
        raise ValueError("A varredura temporal de sigma requer a lista fading.sigmas_db no config.json.")

    repeticoes = max(1, int(repeticoes))
    cenarios = []
    for sigma in sigmas:
        cfg_sigma = construir_configuracao_fading_sigma(simulation_base, sigma)
        sufixo_sigma = f"sigma_{sigma:g}db".replace(".", "p")
        cenarios.append(
            (
                f"temporal_{modo_trajetoria}_{sufixo_sigma}_com_histerese_ttt",
                cfg_sigma,
            )
        )
        cenarios.append(
            (
                f"temporal_{modo_trajetoria}_{sufixo_sigma}_sem_histerese_ttt",
                construir_configuracao_variada(
                    cfg_sigma,
                    a3_margem=0.0,
                    ttt_padrao_segundos=0.0,
                ),
            )
        )

    print(
        "Executando varredura temporal barata de sigma | "
        f"trajetoria={modo_trajetoria} | "
        f"repeticoes={repeticoes} | "
        f"sigmas={', '.join(f'{sigma:g}dB' for sigma in sigmas)}"
    )

    resultados = []
    for nome, cfg in cenarios:
        print(
            f"  {nome}: sigma={cfg.fading.sigma_db}dB "
            f"fading={cfg.fading.habilitado} "
            f"tau={cfg.fading.tempo_correlacao_s}s "
            f"a3={cfg.torres[0].limiares_ho.a3_margem}dB "
            f"ttt={cfg.runtime.ttt_padrao_segundos}s"
        )
        for rodada in range(1, repeticoes + 1):
            resultado = executar_temporal_fading(
                cfg,
                configuracao_nome=nome,
                modo_trajetoria=modo_trajetoria,
                rodada=rodada,
                seed=cfg.fading.seed if cfg.fading.seed is not None else rodada,
                posicao_estatica=posicao_estatica,
            )
            resultados.append(resultado)
            print(
                f"    rodada={rodada}/{repeticoes} "
                f"handovers={resultado['handovers']} "
                f"ping_pongs={resultado['ping_pongs']} "
                f"falhas_ttt={resultado['falhas_ttt']}"
            )

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    salvar_relatorio_temporal_fading_csv(
        resultados,
        caminho_resultado(
            "varredura_sigma_temporal",
            f"resultado_temporal_varredura_sigma_{modo_trajetoria}_{timestamp}.csv",
        ),
    )
    return resultados


def rodar_varredura_sigma_borda_estatica(
    simulation_base,
    *,
    repeticoes=1,
    offset_db=1.0,
):
    sigmas = tuple(simulation_base.fading.sigmas_db)
    if not sigmas:
        raise ValueError("A varredura de borda estatica requer a lista fading.sigmas_db no config.json.")

    info_borda = calcular_ponto_perto_borda_a3(simulation_base, offset_db=offset_db)
    posicao = info_borda["posicao"]
    repeticoes = max(1, int(repeticoes))
    resultados = []

    print(
        "Executando varredura de sigma com UE parada perto da borda A3 | "
        f"posicao=({posicao[0]:.0f}, {posicao[1]:.0f}) | "
        f"delta_base={info_borda['delta_base_db']:.3f}dB | "
        f"alvo_delta={info_borda['alvo_delta_db']:.3f}dB | "
        f"offset={info_borda['offset_db']:.3f}dB | "
        f"repeticoes={repeticoes} | "
        f"duracao={simulation_base.execucao.duracao_total_segundos}s | "
        f"sigmas={', '.join(f'{sigma:g}dB' for sigma in sigmas)}"
    )

    for sigma in sigmas:
        cfg_sigma = construir_configuracao_fading_sigma(simulation_base, sigma)
        sufixo_sigma = f"sigma_{sigma:g}db".replace(".", "p")
        nome = f"borda_estatica_{sufixo_sigma}"
        print(
            f"  {nome}: sigma={cfg_sigma.fading.sigma_db}dB "
            f"tau={cfg_sigma.fading.tempo_correlacao_s}s "
            f"a3={cfg_sigma.torres[0].limiares_ho.a3_margem}dB "
            f"ttt={cfg_sigma.runtime.ttt_padrao_segundos}s"
        )
        for rodada in range(1, repeticoes + 1):
            resultado = executar_rodada_simulacao_tradicional(
                cfg_sigma,
                modelo_mobilidade="estatico",
                configuracao_nome=nome,
                rodada=rodada,
                total_rodadas=repeticoes,
                posicao_inicial_ue=posicao,
            )
            resultado.update(
                {
                    "posicao_ue": posicao,
                    "delta_base_db": info_borda["delta_base_db"],
                    "alvo_delta_db": info_borda["alvo_delta_db"],
                    "offset_borda_db": info_borda["offset_db"],
                }
            )
            resultados.append(resultado)
            print(
                f"    rodada={rodada}/{repeticoes} "
                f"handovers={resultado['handovers']} "
                f"ping_pongs={resultado['ping_pongs']} "
                f"quedas_ttt={resultado['quedas_ttt']} "
                f"falhas_ttt={resultado['falhas_ttt']}"
            )

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    salvar_relatorio_simulacao_tradicional_csv(
        resultados,
        caminho_resultado(
            "borda_estatica_sigma",
            f"resultado_borda_estatica_sigma_{timestamp}.csv",
        ),
    )
    return resultados


def executar_cenario_tabela(simulation_base, linha, indice_cenario):
    modo_execucao = str(_obter(linha, "modo_execucao", "modo", "tipo", padrao="temporal")).strip().lower()
    if modo_execucao == "temporal_fading":
        modo_execucao = "temporal"
    if modo_execucao == "simulacao_tradicional":
        modo_execucao = "tradicional"

    cfg = construir_configuracao_por_linha(simulation_base, linha)
    repeticoes = max(1, _parse_int(_obter(linha, "repeticoes", "execucoes", padrao=1), padrao=1))
    resultados = []

    if modo_execucao == "temporal":
        modo_trajetoria = str(
            _obter(linha, "temporal_trajetoria", "trajetoria", "mobilidade", padrao="2d_config")
        ).strip()
        posicao = _parse_posicao_estatica(_obter(linha, "posicao_estatica", "posicao_ue", padrao=None))
        for rodada in range(1, repeticoes + 1):
            seed_execucao = _seed_execucao(linha, rodada)
            cfg_rodada = _configuracao_com_seed(cfg, seed_execucao)
            cfg_rodada, info_torres = _configurar_torres_aleatorias_por_linha(
                cfg_rodada,
                linha,
                rodada,
                seed_execucao,
            )
            _fixar_seed_execucao(seed_execucao)
            resultado = executar_temporal_fading(
                cfg_rodada,
                configuracao_nome=str(_obter(linha, "cenario", "configuracao", padrao=f"cenario_{indice_cenario}")),
                modo_trajetoria=modo_trajetoria,
                rodada=rodada,
                seed=seed_execucao,
                posicao_estatica=posicao,
            )
            resultado["seed_execucao"] = seed_execucao
            resultado.update(info_torres)
            resultados.append(normalizar_resultado_tabela(resultado, linha, indice_cenario, modo_execucao))
        return resultados

    if modo_execucao == "tradicional":
        mobilidade = str(_obter(linha, "mobilidade", "modelo", padrao="rwp_2d")).strip()
        posicao = _parse_posicao_estatica(_obter(linha, "posicao_estatica", "posicao_ue", padrao=None))
        limite_destinos = _parse_int(
            _obter(linha, "tradicional_rodadas", "destinos", "rodadas", padrao=None),
            padrao=None,
        )
        for rodada in range(1, repeticoes + 1):
            seed_execucao = _seed_execucao(linha, rodada)
            cfg_rodada = _configuracao_com_seed(cfg, seed_execucao)
            cfg_rodada, info_torres = _configurar_torres_aleatorias_por_linha(
                cfg_rodada,
                linha,
                rodada,
                seed_execucao,
            )
            _fixar_seed_execucao(seed_execucao)
            resultado = executar_rodada_simulacao_tradicional(
                cfg_rodada,
                modelo_mobilidade=mobilidade,
                configuracao_nome=str(_obter(linha, "cenario", "configuracao", padrao=f"cenario_{indice_cenario}")),
                rodada=rodada,
                total_rodadas=repeticoes,
                posicao_inicial_ue=posicao,
                limite_destinos=limite_destinos,
                log_intervalo_passos=0,
            )
            resultado["seed_execucao"] = seed_execucao
            resultado.update(info_torres)
            resultados.append(normalizar_resultado_tabela(resultado, linha, indice_cenario, modo_execucao))
        return resultados

    if modo_execucao == "monte_carlo":
        mobilidade = str(_obter(linha, "mobilidade", "modelo", padrao="rwp_2d")).strip()
        quantidade_duplas = _parse_int(
            _obter(linha, "duplas", "limite_duplas_destino", "rodadas", padrao=None),
            padrao=None,
        )
        if not quantidade_duplas or quantidade_duplas <= 0:
            raise ValueError("Cenario Monte Carlo requer coluna rodadas, duplas ou limite_duplas_destino positiva.")
        for rodada in range(1, repeticoes + 1):
            seed_execucao = _seed_execucao(linha, rodada)
            cfg_rodada = _configuracao_com_seed(cfg, seed_execucao)
            cfg_rodada, info_torres = _configurar_torres_aleatorias_por_linha(
                cfg_rodada,
                linha,
                rodada,
                seed_execucao,
            )
            _fixar_seed_execucao(seed_execucao)
            simulador = MonteCarlo(
                simulation_config=cfg_rodada,
                quantidade_duplas=quantidade_duplas,
                rodada_atual=rodada,
                total_rodadas=repeticoes,
                seed=seed_execucao,
                modelo_mobilidade=mobilidade,
            )
            resultado = simulador.executar()
            resultado.update(
                {
                    "configuracao": str(_obter(linha, "cenario", "configuracao", padrao=f"cenario_{indice_cenario}")),
                    "modelo_mobilidade": mobilidade,
                    "ttt_padrao_segundos": cfg_rodada.runtime.ttt_padrao_segundos,
                    "a3_margem_dB": cfg_rodada.torres[0].limiares_ho.a3_margem,
                    "fading_habilitado": cfg_rodada.fading.habilitado,
                    "fading_sigma_db": cfg_rodada.fading.sigma_db,
                    "fading_tau_s": cfg_rodada.fading.tempo_correlacao_s,
                    "fading_tempo_estabilidade_s": cfg_rodada.fading.tempo_estabilidade_s,
                    "velocidade_ue_ms": cfg_rodada.usuario_principal.velocidade,
                    "seed_execucao": seed_execucao,
                }
            )
            resultado.update(info_torres)
            resultados.append(normalizar_resultado_tabela(resultado, linha, indice_cenario, modo_execucao))
        return resultados

    if modo_execucao in ("borda_estatica", "borda_estatica_sigma"):
        offset_db = _parse_float(_obter(linha, "borda_offset_db", "offset_db", padrao=1.0), padrao=1.0)
        for rodada in range(1, repeticoes + 1):
            seed_execucao = _seed_execucao(linha, rodada)
            cfg_rodada = _configuracao_com_seed(cfg, seed_execucao)
            cfg_rodada, info_torres = _configurar_torres_aleatorias_por_linha(
                cfg_rodada,
                linha,
                rodada,
                seed_execucao,
            )
            info_borda = calcular_ponto_perto_borda_a3(cfg_rodada, offset_db=offset_db)
            posicao = info_borda["posicao"]
            _fixar_seed_execucao(seed_execucao)
            resultado = executar_rodada_simulacao_tradicional(
                cfg_rodada,
                modelo_mobilidade="estatico",
                configuracao_nome=str(_obter(linha, "cenario", "configuracao", padrao=f"cenario_{indice_cenario}")),
                rodada=rodada,
                total_rodadas=repeticoes,
                posicao_inicial_ue=posicao,
            )
            resultado.update(
                {
                    "posicao_ue": posicao,
                    "delta_base_db": info_borda["delta_base_db"],
                    "alvo_delta_db": info_borda["alvo_delta_db"],
                    "offset_borda_db": info_borda["offset_db"],
                    "seed_execucao": seed_execucao,
                }
            )
            resultado.update(info_torres)
            resultados.append(normalizar_resultado_tabela(resultado, linha, indice_cenario, modo_execucao))
        return resultados

    raise ValueError(f"Modo de execucao de tabela desconhecido: {modo_execucao}")


def rodar_tabela_cenarios(simulation_base, caminho_tabela):
    with open(caminho_tabela, encoding="utf-8", newline="") as arquivo:
        leitor = csv.DictReader(arquivo)
        linhas_base = list(leitor)

    if not linhas_base:
        raise ValueError("A tabela de cenarios esta vazia.")

    linhas_expandidas = []
    for linha in linhas_base:
        linhas_expandidas.extend(_expandir_linha_cenario(linha))

    print(
        "Executando tabela de cenarios | "
        f"arquivo={caminho_tabela} | "
        f"linhas_base={len(linhas_base)} | "
        f"cenarios_expandidos={len(linhas_expandidas)}"
    )

    resultados = []
    for indice, linha in enumerate(linhas_expandidas, start=1):
        print(
            f"  cenario={indice}/{len(linhas_expandidas)} "
            f"modo={_obter(linha, 'modo_execucao', 'modo', 'tipo', padrao='temporal')} "
            f"sigma={_obter(linha, 'sigma_db', 'sigma', padrao='')} "
            f"histerese={_obter(linha, 'histerese', padrao='')} "
            f"ttt={_obter(linha, 'ttt', 'ttt_habilitado', padrao='')}"
        )
        resultados.extend(executar_cenario_tabela(simulation_base, linha, indice))

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    caminho = caminho_resultado(
        "tabela_cenarios",
        f"resultado_tabela_cenarios_{timestamp}.csv",
    )
    salvar_csv(resultados, caminho)
    return resultados


def _executar_cenario_tabela_worker(args):
    simulation_base, linha, indice = args
    return indice, linha, executar_cenario_tabela(simulation_base, linha, indice)


def rodar_json_cenarios(simulation_base, caminho_json):
    with open(caminho_json, encoding="utf-8") as arquivo:
        dados = json.load(arquivo)

    if isinstance(dados, dict):
        cenarios_base = dados.get("cenarios", [])
        pasta_resultados = _normalizar_nome_pasta_resultado(
            dados.get("pasta_resultados", dados.get("pasta_saida", "json_cenarios"))
        )
        workers_json = max(1, int(dados.get("workers_json", dados.get("workers", 1))))
    elif isinstance(dados, list):
        cenarios_base = dados
        pasta_resultados = "json_cenarios"
        workers_json = 1
    else:
        raise ValueError("O JSON de cenarios deve ser uma lista ou conter a chave 'cenarios'.")

    if not cenarios_base:
        raise ValueError("O JSON de cenarios esta vazio.")

    linhas_expandidas = []
    for cenario in cenarios_base:
        if not isinstance(cenario, dict):
            raise ValueError("Cada cenario no JSON deve ser um objeto.")
        cenario = _preparar_cenario_json(simulation_base, cenario)
        linhas_expandidas.extend(_expandir_linha_json(cenario))

    print(
        "Executando JSON de cenarios | "
        f"arquivo={caminho_json} | "
        f"cenarios_base={len(cenarios_base)} | "
        f"cenarios_expandidos={len(linhas_expandidas)} | "
        f"workers={workers_json}"
    )

    nome_json = os.path.splitext(os.path.basename(caminho_json))[0]
    nome_json = _normalizar_nome_coluna(nome_json)
    caminho_checkpoint = caminho_resultado(
        pasta_resultados,
        f"checkpoint_{nome_json}.csv",
    )
    caminho_estado = caminho_checkpoint + ".state"
    estado_concluido = _carregar_estado_checkpoint(caminho_estado)

    resultados = []
    tarefas = [
        (indice, linha)
        for indice, linha in enumerate(linhas_expandidas, start=1)
        if _chave_estado_json(linha) not in estado_concluido
    ]
    if estado_concluido:
        print(
            f"Checkpoint detectado: {len(linhas_expandidas) - len(tarefas)} "
            f"cenario(s) ja concluido(s)."
        )

    def registrar_resultado(indice, linha, resultados_cenario):
        linhas_csv = _linhas_json_cenarios_csv(resultados_cenario)
        anexar_csv(linhas_csv, caminho_checkpoint, COLUNAS_JSON_CENARIOS)
        _anexar_estado_checkpoint(caminho_estado, _chave_estado_json(linha))
        resultados.extend(resultados_cenario)

        handovers = sum(
            float(resultado.get("handovers_resultado", resultado.get("handovers", 0)) or 0)
            for resultado in resultados_cenario
        )
        ping_pongs = sum(
            float(resultado.get("ping_pongs_resultado", resultado.get("ping_pongs", 0)) or 0)
            for resultado in resultados_cenario
        )
        print(
            f"  concluido={indice}/{len(linhas_expandidas)} "
            f"execucoes={len(resultados_cenario)} "
            f"handovers={handovers:g} "
            f"ping_pongs={ping_pongs:g}"
        )

    def imprimir_inicio(indice, linha):
        print(
            f"  cenario={indice}/{len(linhas_expandidas)} "
            f"modo={_obter(linha, 'modo_execucao', 'modo', 'tipo', padrao='temporal')} "
            f"sigma={_obter(linha, 'sigma_db', 'sigma', padrao='')} "
            f"histerese={_obter(linha, 'histerese', padrao='padrao')} "
            f"ttt={_obter(linha, 'ttt', 'ttt_habilitado', padrao='padrao')} "
            f"delta_t={_obter(linha, 'delta_t_s', 'granularidade_tempo_s', padrao='config')} "
            f"estabilidade={_obter(linha, 'tempo_estabilidade_s', 'estabilidade_s', padrao='config')}"
        )

    if workers_json > 1 and len(tarefas) > 1:
        with ProcessPoolExecutor(max_workers=workers_json) as executor:
            futuros = {}
            for indice, linha in tarefas:
                imprimir_inicio(indice, linha)
                futuro = executor.submit(_executar_cenario_tabela_worker, (simulation_base, linha, indice))
                futuros[futuro] = (indice, linha)
            for futuro in as_completed(futuros):
                indice, linha = futuros[futuro]
                _, _, resultados_cenario = futuro.result()
                registrar_resultado(indice, linha, resultados_cenario)
    else:
        for indice, linha in tarefas:
            imprimir_inicio(indice, linha)
            resultados_cenario = executar_cenario_tabela(simulation_base, linha, indice)
            registrar_resultado(indice, linha, resultados_cenario)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    caminho = caminho_resultado(
        pasta_resultados,
        f"resultado_json_cenarios_{timestamp}.csv",
    )
    if os.path.exists(caminho_checkpoint):
        shutil.copyfile(caminho_checkpoint, caminho)
        print(f"Resultados salvos em: {caminho}")

    linhas_checkpoint = []
    if os.path.exists(caminho_checkpoint):
        with open(caminho_checkpoint, encoding="utf-8", newline="") as arquivo:
            linhas_checkpoint = list(csv.DictReader(arquivo))

    if _tem_grupos_repetidos_para_resumo(linhas_checkpoint):
        caminho_resumo = caminho_resultado(
            pasta_resultados,
            f"resumo_json_cenarios_{timestamp}.csv",
        )
        salvar_resumo_json_cenarios_csv(linhas_checkpoint, caminho_resumo)
    return resultados


def rodar_linear_parado_fading(simulation_config, posicao_estatica=None):
    if posicao_estatica is None:
        posicao_estatica = calcular_ponto_medio_primeiras_torres(simulation_config)

    cenarios = [
        (
            "linear_parado_com_histerese_ttt",
            simulation_config,
        ),
        (
            "linear_parado_sem_histerese_ttt",
            construir_configuracao_variada(
                simulation_config,
                a3_margem=0.0,
                ttt_padrao_segundos=0.0,
            ),
        ),
    ]

    print(
        "Executando modelo linear parado no ponto "
        f"({posicao_estatica[0]:.0f}, {posicao_estatica[1]:.0f}) | "
        f"duracao={simulation_config.execucao.duracao_total_segundos}s | "
        f"delta_t={simulation_config.execucao.delta_t_segundos}s | "
        f"fading_sigma={simulation_config.fading.sigma_db}dB | "
        f"fading_habilitado={simulation_config.fading.habilitado}"
    )

    resultados = []
    for nome, cfg in cenarios:
        engine = montar_engine(
            cfg,
            modelo_mobilidade="estatico",
            limite_duplas_destino=None,
            posicao_inicial_ue=posicao_estatica,
        )
        engine.debug_mode = False
        engine.imprimir_resumo_final = False
        rodar_simulacao_pura(engine, exibir_contador_destinos=False)

        resultado = {
            "cenario": nome,
            "a3_margem_db": cfg.torres[0].limiares_ho.a3_margem,
            "ttt_s": cfg.runtime.ttt_padrao_segundos,
            "handovers": engine.dados_handover.sucessos,
            "ping_pongs": engine.dados_handover.ping_pongs,
            "quedas_ttt": engine.dados_handover.quedas_ttt,
            "falhas_ttt": engine.dados_handover.falhas_ttt,
        }
        resultados.append(resultado)

        print(
            f"{nome}: "
            f"a3={resultado['a3_margem_db']}dB  "
            f"ttt={resultado['ttt_s']}s  "
            f"handovers={resultado['handovers']}  "
            f"ping_pongs={resultado['ping_pongs']}  "
            f"quedas_ttt={resultado['quedas_ttt']}  "
            f"falhas_ttt={resultado['falhas_ttt']}"
        )

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    salvar_relatorio_linear_parado_fading_csv(
        resultados,
        simulation_config,
        posicao_estatica,
        caminho_resultado(
            "linear_parado_fading",
            f"resultado_linear_parado_fading_{timestamp}.csv",
        ),
    )

    return resultados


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
        choices=("manual", "rwp_2d", "rwp_codigo", "rwp_linear", "estatico"),
        default="manual",
        help=(
            "Modelo de mobilidade do UE. "
            "'rwp_2d' usa o RWP sobre toda a BoundingBox; "
            "'rwp_codigo' permanece como alias compativel desse mesmo modo. "
            "Padrao: manual."
        ),
    )
    parser.add_argument(
        "--posicao-estatica",
        type=_parse_posicao_estatica,
        default=None,
        help=(
            "Posicao inicial do UE no modo --mobilidade estatico, no formato x,y "
            "ou [x,y]. Sem esse argumento, usa o centro da BoundingBox."
        ),
    )
    parser.add_argument(
        "--fading-sigma-db",
        type=float,
        default=None,
        help=(
            "Ativa fading gaussiano simples com o sigma informado em dB. "
            "Exemplo: --fading-sigma-db 4."
        ),
    )
    parser.add_argument(
        "--fading-seed",
        type=int,
        default=None,
        help="Seed opcional para reproduzir as amostras do fading gaussiano.",
    )
    parser.add_argument(
        "--fading-tau-s",
        type=float,
        default=None,
        help=(
            "Tempo de correlacao temporal do fading em segundos. "
            "Use 0 para fading independente a cada medicao."
        ),
    )
    parser.add_argument(
        "--sem-fading",
        action="store_true",
        help="Desativa o fading mesmo que ele esteja habilitado no config.json.",
    )
    parser.add_argument(
        "--duracao-segundos",
        type=float,
        default=None,
        help="Sobrescreve a duracao total da simulacao para esta execucao.",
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
    parser.add_argument(
        "--gui-modo",
        choices=("normal", "inspecao_p1_p2"),
        default="normal",
        help=(
            "Comportamento da GUI. "
            "'normal' usa clique para destinos manuais; "
            "'inspecao_p1_p2' usa clique para teleportar a UE e destacar o P2 correspondente."
        ),
    )
    parser.add_argument(
        "--matriz-monte-carlo",
        action="store_true",
        help=(
            "Executa as combinacoes do estudo 2x2x2: "
            "linear/2d x com/sem fading x com/sem histerese+TTT, sempre sem GUI e com a mesma "
            "quantidade de duplas por rodada dada em --limite-duplas-destino."
        ),
    )
    parser.add_argument(
        "--varredura-sigma-fading-2d",
        action="store_true",
        help=(
            "Executa apenas cenarios 2D com fading para cada valor de fading.sigmas_db "
            "do config.json, comparando com histerese+TTT e sem histerese+sem TTT."
        ),
    )
    parser.add_argument(
        "--temporal-fading",
        action="store_true",
        help=(
            "Executa o simulador temporal barato com estado de celula, fading AR(1), "
            "TTT acumulado e ping-pong temporal."
        ),
    )
    parser.add_argument(
        "--varredura-sigma-temporal",
        action="store_true",
        help=(
            "Executa o simulador temporal barato para cada valor de fading.sigmas_db, "
            "comparando com histerese+TTT e sem histerese+sem TTT."
        ),
    )
    parser.add_argument(
        "--varredura-sigma-borda-estatica",
        action="store_true",
        help=(
            "Executa a UE parada perto da borda A3 T0->T1 e varia somente "
            "os valores de fading.sigmas_db."
        ),
    )
    parser.add_argument(
        "--tabela-cenarios",
        default=None,
        help=(
            "Caminho de um CSV de cenarios. Cada linha define parametros; celulas com listas "
            "como [0,4,20] sao expandidas em multiplas execucoes."
        ),
    )
    parser.add_argument(
        "--json-cenarios",
        default=None,
        help=(
            "Caminho de um JSON de cenarios. Arrays como \"sigma_db\": [0, 4, 20] "
            "sao expandidos em multiplas execucoes."
        ),
    )
    parser.add_argument(
        "--borda-offset-db",
        type=float,
        default=1.0,
        help=(
            "Distancia em dB antes da borda A3 usada em --varredura-sigma-borda-estatica. "
            "Padrao: 1.0."
        ),
    )
    parser.add_argument(
        "--temporal-trajetoria",
        choices=("estatico", "linear", "2d_config"),
        default="2d_config",
        help=(
            "Trajetoria usada pelo simulador temporal barato. "
            "'estatico' usa a posicao estatica ou o meio das torres; "
            "'linear' percorre o segmento entre as duas primeiras torres; "
            "'2d_config' percorre a trajetoria configurada do usuario."
        ),
    )
    parser.add_argument(
        "--temporal-repeticoes",
        type=int,
        default=1,
        help="Quantidade de repeticoes independentes para os modos temporais baratos. Padrao: 1.",
    )
    parser.add_argument(
        "--simulacao-tradicional",
        action="store_true",
        help=(
            "Executa o simulador completo passo a passo no console, usando SimulationEngine.step(), "
            "sem Monte Carlo e sem precomputacao probabilistica."
        ),
    )
    parser.add_argument(
        "--tradicional-repeticoes",
        type=int,
        default=1,
        help="Quantidade de repeticoes independentes para --simulacao-tradicional. Padrao: 1.",
    )
    parser.add_argument(
        "--tradicional-rodadas",
        type=int,
        default=None,
        help=(
            "Quantidade de destinos escolhidos pelo modelo de mobilidade em --simulacao-tradicional. "
            "Quando informado, substitui --duracao-segundos apenas nesse modo."
        ),
    )
    parser.add_argument(
        "--tradicional-log-intervalo",
        type=int,
        default=10000,
        help=(
            "Intervalo, em passos SimulationEngine.step(), para imprimir progresso em "
            "--simulacao-tradicional quando --tradicional-rodadas e usado. Use 0 para desativar."
        ),
    )
    parser.add_argument(
        "--linear-parado-fading",
        action="store_true",
        help=(
            "Executa o modelo linear parado no meio das duas primeiras torres "
            "em duas configuracoes: com histerese+TTT e sem histerese+sem TTT."
        ),
    )
    return parser.parse_args()


def main():
    args = parse_args()
    project_config = load_project_config()
    simulation_config = configurar_fading_por_args(project_config.simulacao_base, args)
    simulation_config = configurar_duracao_por_args(simulation_config, args)

    if args.modo == "gui":
        if (
            args.matriz_monte_carlo
            or args.varredura_sigma_fading_2d
            or args.temporal_fading
            or args.varredura_sigma_temporal
            or args.varredura_sigma_borda_estatica
            or args.tabela_cenarios
            or args.json_cenarios
            or args.simulacao_tradicional
            or args.linear_parado_fading
        ):
            raise ValueError(
                "--matriz-monte-carlo, --varredura-sigma-fading-2d, --temporal-fading, "
                "--varredura-sigma-temporal, --varredura-sigma-borda-estatica, "
                "--tabela-cenarios, --json-cenarios, --simulacao-tradicional e --linear-parado-fading "
                "so podem ser usados em modo console."
            )
        engine = montar_engine(
            simulation_config,
            modelo_mobilidade=args.mobilidade,
            limite_duplas_destino=args.limite_duplas_destino,
            posicao_inicial_ue=args.posicao_estatica,
        )
        root = tk.Tk()
        app = SimulationApp(root, engine, simulation_config, gui_mode=args.gui_modo)
        root.mainloop()
        return

    if args.matriz_monte_carlo:
        rodar_matriz_monte_carlo(
            simulation_config,
            limite_duplas_destino=args.limite_duplas_destino,
            workers=args.workers,
        )
        return

    if args.varredura_sigma_fading_2d:
        rodar_varredura_sigma_fading_2d(
            simulation_config,
            limite_duplas_destino=args.limite_duplas_destino,
            workers=args.workers,
        )
        return

    if args.temporal_fading:
        rodar_temporal_fading(
            simulation_config,
            modo_trajetoria=args.temporal_trajetoria,
            repeticoes=args.temporal_repeticoes,
            posicao_estatica=args.posicao_estatica,
        )
        return

    if args.varredura_sigma_temporal:
        rodar_varredura_sigma_temporal(
            simulation_config,
            modo_trajetoria=args.temporal_trajetoria,
            repeticoes=args.temporal_repeticoes,
            posicao_estatica=args.posicao_estatica,
        )
        return

    if args.varredura_sigma_borda_estatica:
        rodar_varredura_sigma_borda_estatica(
            simulation_config,
            repeticoes=args.tradicional_repeticoes,
            offset_db=args.borda_offset_db,
        )
        return

    if args.tabela_cenarios:
        rodar_tabela_cenarios(
            simulation_config,
            args.tabela_cenarios,
        )
        return

    if args.json_cenarios:
        rodar_json_cenarios(
            simulation_config,
            args.json_cenarios,
        )
        return

    if args.simulacao_tradicional:
        rodar_simulacao_tradicional(
            simulation_config,
            modelo_mobilidade=args.mobilidade,
            repeticoes=args.tradicional_repeticoes,
            posicao_inicial_ue=args.posicao_estatica,
            limite_destinos=args.tradicional_rodadas,
            log_intervalo_passos=args.tradicional_log_intervalo,
        )
        return

    if args.linear_parado_fading:
        rodar_linear_parado_fading(
            simulation_config,
            posicao_estatica=args.posicao_estatica,
        )
        return

    if args.mobilidade == "manual":
        print("Modo manual selecionado: executando uma simulacao unica com coordenadas interativas.")
        engine = montar_engine(
            simulation_config,
            modelo_mobilidade=args.mobilidade,
            limite_duplas_destino=args.limite_duplas_destino,
            posicao_inicial_ue=args.posicao_estatica,
        )
        engine.debug_mode = False
        rodar_simulacao_manual_console(engine)
        return

    if args.mobilidade == "estatico":
        print("Modo estatico selecionado: UE parada; handovers dependem das medicoes com fading.")
        engine = montar_engine(
            simulation_config,
            modelo_mobilidade=args.mobilidade,
            limite_duplas_destino=None,
            posicao_inicial_ue=args.posicao_estatica,
        )
        engine.debug_mode = False
        rodar_simulacao_pura(engine, exibir_contador_destinos=False)
        return

    if args.limite_duplas_destino is None:
        rodar_simulacao_console_automatica(
            simulation_config,
            modelo_mobilidade=args.mobilidade,
            posicao_inicial_ue=args.posicao_estatica,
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
