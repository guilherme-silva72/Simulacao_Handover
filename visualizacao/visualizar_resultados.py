from pathlib import Path

import pandas as pd


try:
    RAIZ_PROJETO = Path(__file__).resolve().parents[1]
except NameError:
    RAIZ_PROJETO = Path("..").resolve()
PASTA_RESULTADOS = RAIZ_PROJETO / "resultados" / "json_cenarios"


def csv_mais_recente(pasta=PASTA_RESULTADOS):
    arquivos = sorted(Path(pasta).glob("*.csv"), key=lambda p: p.stat().st_mtime)
    if not arquivos:
        raise FileNotFoundError(f"Nenhum CSV encontrado em {pasta}")
    return arquivos[-1]


def carregar_resultados(caminho_csv=None):
    caminho = Path(caminho_csv) if caminho_csv else csv_mais_recente()
    df = pd.read_csv(caminho)
    df.attrs["arquivo_origem"] = str(caminho)
    return df


def limpar_resultados(df):
    colunas_relevantes = [
        "cenario",
        "modo_execucao",
        "mobilidade",
        "modelo_mobilidade",
        "sigma_db",
        "histerese",
        "ttt",
        "a3_margem_dB",
        "ttt_padrao_segundos",
        "fading_tau_s",
        "rodadas_resultado",
        "destinos_gerados",
        "duracao_s",
        "handovers_resultado",
        "ping_pongs_resultado",
        "ping_pongs_por_rodada",
        "ping_pongs_por_handover",
        "percentual_ping_pongs_por_rodada",
        "percentual_ping_pongs_por_handover",
        "quedas_ttt",
        "falhas_ttt",
    ]
    colunas_existentes = [col for col in colunas_relevantes if col in df.columns]
    limpo = df[colunas_existentes].copy()

    numericas = [
        "sigma_db",
        "a3_margem_dB",
        "ttt_padrao_segundos",
        "fading_tau_s",
        "rodadas_resultado",
        "destinos_gerados",
        "duracao_s",
        "handovers_resultado",
        "ping_pongs_resultado",
        "ping_pongs_por_rodada",
        "ping_pongs_por_handover",
        "percentual_ping_pongs_por_rodada",
        "percentual_ping_pongs_por_handover",
        "quedas_ttt",
        "falhas_ttt",
    ]
    for coluna in numericas:
        if coluna in limpo.columns:
            limpo[coluna] = pd.to_numeric(limpo[coluna], errors="coerce")

    return limpo


def resumir_resultados(df_limpo):
    chaves = [
        col
        for col in [
            "cenario",
            "modo_execucao",
            "mobilidade",
            "sigma_db",
            "histerese",
            "ttt",
            "a3_margem_dB",
            "ttt_padrao_segundos",
            "fading_tau_s",
        ]
        if col in df_limpo.columns
    ]

    metricas = {
        "rodadas_resultado": "sum",
        "destinos_gerados": "sum",
        "duracao_s": "sum",
        "handovers_resultado": "sum",
        "ping_pongs_resultado": "sum",
        "quedas_ttt": "sum",
        "falhas_ttt": "sum",
        "ping_pongs_por_rodada": "mean",
        "ping_pongs_por_handover": "mean",
        "percentual_ping_pongs_por_rodada": "mean",
        "percentual_ping_pongs_por_handover": "mean",
    }
    metricas = {k: v for k, v in metricas.items() if k in df_limpo.columns}

    resumo = (
        df_limpo.groupby(chaves, dropna=False)
        .agg(metricas)
        .reset_index()
        .sort_values([c for c in ["sigma_db", "histerese", "ttt"] if c in chaves])
    )
    return resumo


df_bruto = carregar_resultados()
df = limpar_resultados(df_bruto)
resumo = resumir_resultados(df)

print("Arquivo carregado:", df_bruto.attrs["arquivo_origem"])
print("Linhas brutas:", len(df_bruto))
print("Linhas limpas:", len(df))

df
