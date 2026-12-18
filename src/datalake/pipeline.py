"""Etapas do pipeline. A DAG do Airflow e a linha de comando chamam estas funções."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb

from . import quality
from .config import CAPITAIS, DATASETS_ONS, Config
from .lake import Lake, carimbo_ingestao
from .sources import ibge, ons, open_meteo

log = logging.getLogger(__name__)

SQL = Path(__file__).parent / "sql"
FUSO = ZoneInfo("America/Sao_Paulo")


@dataclass(frozen=True)
class Tabela:
    nome: str
    camada: str
    particoes: tuple[str, ...] = ()

    def consulta(self, lake: Lake) -> str:
        texto = (SQL / self.camada / f"{self.nome}.sql").read_text(encoding="utf-8")
        return texto.replace("{bronze}", lake.uri("bronze"))


SILVER = {
    t.nome: t
    for t in (
        Tabela("estados", "silver"),
        Tabela("populacao_estados", "silver"),
        Tabela("carga_diaria", "silver"),
        Tabela("geracao_horaria", "silver", particoes=("ano",)),
        Tabela("reservatorios_diario", "silver"),
        Tabela("clima_diario", "silver"),
    )
}
GRUPOS_SILVER = {
    "ibge": ("estados", "populacao_estados"),
    "ons": tuple(DATASETS_ONS),
    "clima": ("clima_diario",),
}
# A ordem importa: sensibilidade_clima lê energia_diaria.
GOLD = (
    Tabela("energia_diaria", "gold"),
    Tabela("matriz_mensal", "gold"),
    Tabela("sensibilidade_clima", "gold"),
    Tabela("clima_capitais_mensal", "gold"),
)


def _contexto(cfg: Config | None) -> tuple[Config, Lake]:
    cfg = cfg or Config.from_env()
    cfg.validar()
    return cfg, Lake(cfg)


def preparar(cfg: Config | None = None) -> str:
    _, lake = _contexto(cfg)
    lake.preparar()
    return lake.raiz


# --------------------------------------------------------------------- bronze
def ingerir_ibge(cfg: Config | None = None) -> dict:
    """Estados, capitais (nome e centroide) e população: retrato completo a cada execução."""
    _, lake = _contexto(cfg)
    ingestao = carimbo_ingestao()
    codigos = [codigo for codigo, _ in CAPITAIS.values()]
    lotes = {
        "estados": ibge.estados(),
        "capitais": ibge.municipios(codigos),
        "capitais_malhas": [ibge.metadados_municipio(codigo) for codigo in codigos],
        "populacao_estados": ibge.populacao_estados(),
    }
    for nome, registros in lotes.items():
        lake.escrever_jsonl(f"bronze/ibge/{nome}/ingestao={ingestao}/dados.jsonl.gz", registros)
    resumo = {"ingestao": ingestao, **{nome: len(r) for nome, r in lotes.items()}}
    log.info("IBGE: %s", resumo)
    return resumo


def ingerir_ons(dataset: str, cfg: Config | None = None) -> dict:
    """Espelha os Parquet anuais do ONS. Baixa só os arquivos cuja versão (ETag) mudou."""
    cfg, lake = _contexto(cfg)
    base = f"bronze/ons/{dataset}"
    manifesto = lake.ler_json(f"{base}/_manifesto.json") or {}
    baixados, sem_mudanca = [], []
    for ano, url in ons.arquivos_anuais(DATASETS_ONS[dataset], cfg.ano_inicio).items():
        destino = f"{base}/ano={ano}/dados.parquet"
        versao = ons.versao(url)
        if versao and manifesto.get(str(ano), {}).get("versao") == versao and lake.existe(destino):
            sem_mudanca.append(ano)
            continue
        conteudo = ons.baixar_parquet(url)
        lake.escrever_bytes(destino, conteudo)
        manifesto[str(ano)] = {
            "url": url,
            "versao": versao,
            "bytes": len(conteudo),
            "ingerido_em": carimbo_ingestao(),
        }
        # Grava o manifesto a cada arquivo: se a tarefa cair, a nova tentativa continua dali.
        lake.escrever_json(f"{base}/_manifesto.json", manifesto)
        baixados.append(ano)
    if not baixados and not sem_mudanca:
        raise RuntimeError(f"Catálogo do ONS sem arquivos de {dataset} desde {cfg.ano_inicio}")
    resumo = {"dataset": dataset, "baixados": baixados, "sem_mudanca": sem_mudanca}
    log.info("ONS: %s", resumo)
    return resumo


def _blocos_anuais(inicio: date, fim: date) -> list[tuple[date, date]]:
    blocos = []
    while inicio <= fim:
        fim_bloco = min(date(inicio.year, 12, 31), fim)
        blocos.append((inicio, fim_bloco))
        inicio = fim_bloco + timedelta(days=1)
    return blocos


def ingerir_clima(cfg: Config | None = None, hoje: date | None = None) -> dict:
    """Clima diário das capitais. Primeira carga desde ANO_INICIO; depois, só os dias recentes."""
    cfg, lake = _contexto(cfg)
    con = lake.conectar()
    lake.registrar_views(con, "silver", ["estados"])
    locais = [
        {"cod_ibge": cod, "latitude": lat, "longitude": lon}
        for cod, lat, lon in con.execute(
            """SELECT cod_ibge_capital, latitude, longitude FROM estados
               WHERE latitude IS NOT NULL ORDER BY cod_uf"""
        ).fetchall()
    ]
    if not locais:
        raise RuntimeError("silver/estados está vazio: rode a ingestão do IBGE antes do clima")

    ontem = (hoje or datetime.now(FUSO).date()) - timedelta(days=1)
    inicio = date(cfg.ano_inicio, 1, 1)
    if lake.tem_arquivos("silver/clima_diario"):
        lake.registrar_views(con, "silver", ["clima_diario"])
        capitais, ultimo = con.execute(
            "SELECT count(DISTINCT cod_ibge), min(ultimo) FROM "
            "(SELECT cod_ibge, max(data) AS ultimo FROM clima_diario GROUP BY cod_ibge)"
        ).fetchone()
        if capitais == len(locais) and ultimo:
            inicio = max(inicio, ultimo - timedelta(days=cfg.clima_dias_reprocessar))

    registros = []
    for i, (de, ate) in enumerate(_blocos_anuais(inicio, ontem)):
        if i:
            time.sleep(cfg.clima_pausa_s)  # respeita o limite de uso gratuito da API
        respostas = open_meteo.clima_diario(locais, de, ate)
        registros += [
            {"_cod_ibge": local["cod_ibge"], **resposta}
            for local, resposta in zip(locais, respostas, strict=True)
        ]
    if not registros:
        return {"inicio": inicio.isoformat(), "fim": ontem.isoformat(), "series": 0}

    ingestao = carimbo_ingestao()
    lake.escrever_jsonl(
        f"bronze/open_meteo/clima_diario/ingestao={ingestao}/dados.jsonl.gz", registros
    )
    resumo = {"inicio": inicio.isoformat(), "fim": ontem.isoformat(), "series": len(registros)}
    log.info("Open-Meteo: %s", resumo)
    return resumo


# ------------------------------------------------------------- silver e gold
def _referencias(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        "CREATE OR REPLACE TEMP TABLE referencia_capitais "
        "(uf VARCHAR, cod_ibge_capital INTEGER, subsistema VARCHAR)"
    )
    con.executemany(
        "INSERT INTO referencia_capitais VALUES (?, ?, ?)",
        [(uf, codigo, subsistema) for uf, (codigo, subsistema) in CAPITAIS.items()],
    )


def construir_silver(tabelas: list[str] | tuple[str, ...], cfg: Config | None = None) -> dict:
    _, lake = _contexto(cfg)
    con = lake.conectar()
    _referencias(con)
    linhas = {}
    for nome in tabelas:
        tabela = SILVER[nome]
        linhas[nome] = lake.gravar_tabela(
            con, tabela.consulta(lake), "silver", nome, tabela.particoes
        )
        log.info("silver/%s: %s linhas", nome, linhas[nome])
    return linhas


def construir_gold(cfg: Config | None = None) -> dict:
    _, lake = _contexto(cfg)
    con = lake.conectar()
    lake.registrar_views(con, "silver", SILVER)
    linhas = {}
    for tabela in GOLD:
        linhas[tabela.nome] = lake.gravar_tabela(
            con, tabela.consulta(lake), "gold", tabela.nome, tabela.particoes
        )
        lake.registrar_views(con, "gold", [tabela.nome])
        log.info("gold/%s: %s linhas", tabela.nome, linhas[tabela.nome])
    return linhas


def validar(camada: str, cfg: Config | None = None) -> list[dict]:
    """Roda as checagens da camada, grava o resultado no lake e falha se houver erro."""
    _, lake = _contexto(cfg)
    con = lake.conectar()
    lake.registrar_views(con, "silver", SILVER)
    if camada == "gold":
        lake.registrar_views(con, "gold", [t.nome for t in GOLD])
    resultados = quality.executar(con, camada)
    ingestao = carimbo_ingestao()
    lake.escrever_jsonl(
        f"qualidade/{camada}/execucao={ingestao}/resultado.jsonl.gz",
        [{**r, "execucao": ingestao} for r in resultados],
    )
    for r in resultados:
        nivel = logging.INFO if r["ok"] else logging.WARNING
        log.log(nivel, "[%s] %s: %s problema(s)", r["severidade"], r["checagem"], r["problemas"])
    quality.exigir_aprovacao(resultados)
    return resultados


def executar_tudo(cfg: Config | None = None) -> None:
    """O mesmo fluxo da DAG, em sequência, para rodar sem Airflow."""
    cfg = cfg or Config.from_env()
    preparar(cfg)
    ingerir_ibge(cfg)
    construir_silver(GRUPOS_SILVER["ibge"], cfg)
    for dataset in DATASETS_ONS:
        ingerir_ons(dataset, cfg)
    construir_silver(GRUPOS_SILVER["ons"], cfg)
    ingerir_clima(cfg)
    construir_silver(GRUPOS_SILVER["clima"], cfg)
    validar("silver", cfg)
    construir_gold(cfg)
    validar("gold", cfg)
