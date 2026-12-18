"""Configuração lida de variáveis de ambiente, mais os dados de referência.

Este módulo não importa nada pesado: a DAG do Airflow o lê durante o parse.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date

# Subsistemas do Sistema Interligado Nacional (SIN), como o ONS os identifica.
SUBSISTEMAS = {
    "N": "Norte",
    "NE": "Nordeste",
    "S": "Sul",
    "SE": "Sudeste/Centro-Oeste",
}

# Conjuntos de dados do ONS (portal dados.ons.org.br): nome no lake -> pacote no CKAN.
DATASETS_ONS = {
    "carga_diaria": "carga-energia",
    "geracao_horaria": "balanco-energia-subsistema",
    "reservatorios_diario": "ear-diario-por-subsistema",
}

# Conjuntos de dados da ANEEL (dadosabertos.aneel.gov.br): nome no lake -> (pacote, arquivo).
DATASETS_ANEEL = {
    # Micro e minigeração distribuída (painéis em telhados, etc.): uma linha por instalação.
    "geracao_distribuida": (
        "relacao-de-empreendimentos-de-geracao-distribuida",
        "empreendimento-geracao-distribuida.parquet",
    ),
    # SIGA: usinas outorgadas, com coordenadas, potência e fase.
    "usinas": (
        "siga-sistema-de-informacoes-de-geracao-da-aneel",
        "siga-empreendimentos-geracao.csv",
    ),
}
# O SIGA também lista microusinas de pessoas físicas pelo nome do titular. Só usinas
# a partir desta potência entram no lake.
USINA_POTENCIA_MINIMA_KW = 1000

# UF -> (código IBGE da capital, subsistema do ONS que atende a UF).
# O clima de cada capital representa o estado, e a média do subsistema é
# ponderada pela população dos estados. Roraima não entra na média: o estado
# foi atendido por sistema isolado durante boa parte do período analisado.
CAPITAIS = {
    "RO": (1100205, "SE"),
    "AC": (1200401, "SE"),
    "AM": (1302603, "N"),
    "RR": (1400100, None),
    "PA": (1501402, "N"),
    "AP": (1600303, "N"),
    "TO": (1721000, "N"),
    "MA": (2111300, "N"),
    "PI": (2211001, "NE"),
    "CE": (2304400, "NE"),
    "RN": (2408102, "NE"),
    "PB": (2507507, "NE"),
    "PE": (2611606, "NE"),
    "AL": (2704302, "NE"),
    "SE": (2800308, "NE"),
    "BA": (2927408, "NE"),
    "MG": (3106200, "SE"),
    "ES": (3205309, "SE"),
    "RJ": (3304557, "SE"),
    "SP": (3550308, "SE"),
    "PR": (4106902, "S"),
    "SC": (4205407, "S"),
    "RS": (4314902, "S"),
    "MS": (5002704, "SE"),
    "MT": (5103403, "SE"),
    "GO": (5208707, "SE"),
    "DF": (5300108, "SE"),
}

VARIAVEIS_CLIMA = (
    "temperature_2m_mean",
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_sum",
    "shortwave_radiation_sum",
    "wind_speed_10m_max",
)


def _int(nome: str, padrao: int) -> int:
    valor = os.environ.get(nome, "").strip()
    return int(valor) if valor else padrao


@dataclass(frozen=True)
class Config:
    # Onde fica o lake: "s3://bucket" (RustFS, MinIO, AWS) ou um diretório local.
    lake_uri: str = "./lake"
    s3_endpoint: str | None = None
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_region: str = "us-east-1"
    s3_use_ssl: bool = False

    # Primeiro ano carregado de todas as fontes.
    ano_inicio: int = 2022
    # Na carga incremental de clima, quantos dias antes do último dado
    # são buscados de novo (a reanálise do Open-Meteo pode revisar dias recentes).
    clima_dias_reprocessar: int = 10
    # Pausa entre blocos anuais da carga inicial de clima, para respeitar
    # o limite de uso gratuito do Open-Meteo.
    clima_pausa_s: int = 15

    @property
    def usa_s3(self) -> bool:
        return self.lake_uri.startswith("s3://")

    @classmethod
    def from_env(cls) -> Config:
        padrao = cls()
        return cls(
            lake_uri=os.environ.get("LAKE_URI", padrao.lake_uri).rstrip("/"),
            s3_endpoint=os.environ.get("S3_ENDPOINT") or None,
            s3_access_key=os.environ.get("S3_ACCESS_KEY") or None,
            s3_secret_key=os.environ.get("S3_SECRET_KEY") or None,
            s3_region=os.environ.get("S3_REGION", padrao.s3_region),
            s3_use_ssl=os.environ.get("S3_USE_SSL", "false").lower() in ("1", "true", "sim"),
            ano_inicio=_int("ANO_INICIO", padrao.ano_inicio),
            clima_dias_reprocessar=_int("CLIMA_DIAS_REPROCESSAR", padrao.clima_dias_reprocessar),
            clima_pausa_s=_int("CLIMA_PAUSA_S", padrao.clima_pausa_s),
        )

    def validar(self) -> None:
        if not 2000 <= self.ano_inicio <= date.today().year:
            raise ValueError(f"ANO_INICIO deve estar entre 2000 e hoje: {self.ano_inicio}")
        if self.usa_s3 and not (self.s3_access_key and self.s3_secret_key):
            raise ValueError("LAKE_URI usa S3, mas faltam S3_ACCESS_KEY e S3_SECRET_KEY")
