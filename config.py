from dataclasses import dataclass, field
import json
from typing import Optional, Tuple


@dataclass(frozen=True)
class HandoverThresholdsConfig:
    a1: float
    a2: float
    a3_margem: float
    a4: float
    a5_1: float
    a5_2: float


@dataclass(frozen=True)
class TowerConfig:
    id_torre: int
    posicao: Tuple[float, float]
    torres_adjacentes: Tuple[int, ...]
    limite_user: Optional[int]
    limiares_ho: HandoverThresholdsConfig


@dataclass(frozen=True)
class UserConfig:
    id_usuario: int
    posicao_inicial: Tuple[float, float]
    velocidade: float
    ligado_a_celula_inicial: Optional[int]
    trajetoria: Tuple[Tuple[float, float], ...]


@dataclass(frozen=True)
class ExecutionConfig:
    duracao_total_segundos: float
    delta_t_segundos: float


@dataclass(frozen=True)
class RuntimeConfig:
    potencia_tx: float
    ttt_padrao_segundos: float
    tempo_critico_ping_pong_segundos: float
    limiar_critico_conexao: float
    world_size: Tuple[float, float]
    window_size: Tuple[int, int]


@dataclass(frozen=True)
class FadingConfig:
    habilitado: bool = False
    sigma_db: float = 0.0
    sigmas_db: Tuple[float, ...] = tuple()
    tempo_correlacao_s: float = 0.0
    tempo_estabilidade_s: float = 0.0
    seed: Optional[int] = None


@dataclass(frozen=True)
class SimulationConfig:
    runtime: RuntimeConfig
    torres: Tuple[TowerConfig, ...]
    usuarios: Tuple[UserConfig, ...]
    execucao: ExecutionConfig
    fading: FadingConfig = field(default_factory=FadingConfig)
    nome_cenario: str = "base"

    @property
    def usuario_principal(self) -> UserConfig:
        return self.usuarios[0]


@dataclass(frozen=True)
class ProjectConfig:
    simulacao_base: SimulationConfig


def _to_tuple_pair(values):
    return (float(values[0]), float(values[1]))


def _parse_runtime(data):
    geral = data["config_geral_torres"]
    return RuntimeConfig(
        potencia_tx=float(geral["potencia_tx"]),
        ttt_padrao_segundos=float(geral["ttt_padrao_segundos"]),
        tempo_critico_ping_pong_segundos=float(geral["tempo_critico_ping_pong_segundos"]),
        limiar_critico_conexao=float(geral["limiar_critico_conexao"]),
        world_size=_to_tuple_pair(geral.get("world_size", (10000.0, 10000.0))),
        window_size=(
            int(geral.get("window_size", [1200, 800])[0]),
            int(geral.get("window_size", [1200, 800])[1]),
        ),
    )


def _parse_tower(index, data):
    limiares = data["limiares_ho"]
    return TowerConfig(
        id_torre=index,
        posicao=_to_tuple_pair(data["posicao"]),
        torres_adjacentes=tuple(data["torres_adjacentes"]),
        limite_user=data.get("limite_user"),
        limiares_ho=HandoverThresholdsConfig(
            a1=float(limiares["A1"]),
            a2=float(limiares["A2"]),
            a3_margem=float(limiares["A3_margem"]),
            a4=float(limiares["A4"]),
            a5_1=float(limiares["A5_1"]),
            a5_2=float(limiares["A5_2"]),
        ),
    )


def _parse_user(data):
    return UserConfig(
        id_usuario=int(data["id"]),
        posicao_inicial=_to_tuple_pair(data["posicao_inicial"]),
        velocidade=float(data["velocidade"]),
        ligado_a_celula_inicial=data.get("ligado_a_celula_inicial"),
        trajetoria=tuple(_to_tuple_pair(ponto) for ponto in data.get("trajetoria", [])),
    )


def _parse_execution(data):
    execucao = data["simulacao_execucao"]
    return ExecutionConfig(
        duracao_total_segundos=float(execucao["DURACAO_TOTAL_SEGUNDOS"]),
        delta_t_segundos=float(execucao["DELTA_T_SEGUNDOS"]),
    )


def _parse_fading(data):
    fading = data.get("fading", data.get("config_geral_torres", {}).get("fading", {}))
    seed = fading.get("seed")
    sigmas = fading.get(
        "sigmas_db",
        fading.get("sigma_db_lista", fading.get("lista_sigma_db", [])),
    )
    return FadingConfig(
        habilitado=bool(fading.get("habilitado", False)),
        sigma_db=float(fading.get("sigma_db", 0.0)),
        sigmas_db=tuple(float(sigma) for sigma in sigmas),
        tempo_correlacao_s=float(fading.get("tempo_correlacao_s", 0.0)),
        tempo_estabilidade_s=float(fading.get("tempo_estabilidade_s", 0.0)),
        seed=None if seed is None else int(seed),
    )


def load_project_config(path="config.json") -> ProjectConfig:
    with open(path, encoding="utf-8") as file:
        data = json.load(file)

    simulacao_base = SimulationConfig(
        runtime=_parse_runtime(data),
        torres=tuple(_parse_tower(i, torre) for i, torre in enumerate(data["torres"])),
        usuarios=tuple(_parse_user(usuario) for usuario in data["usuarios"]),
        execucao=_parse_execution(data),
        fading=_parse_fading(data),
    )
    return ProjectConfig(simulacao_base=simulacao_base)
