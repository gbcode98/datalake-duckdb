"""Etapas do pipeline. A DAG do Airflow e a linha de comando chamam estas funções."""

from __future__ import annotations

import logging
import tempfile
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb

from . import quality
from .config import CAPITAIS, DATASETS_ANEEL, DATASETS_ONS, USINA_POTENCIA_MINIMA_KW, Config
from .lake import Lake, carimbo_ingestao, sql_str
from .sources import aneel, ibge, ons, open_meteo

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
        Tabela("municipios", "silver"),
        Tabela("contornos_uf", "silver"),
        Tabela("populacao_municipios", "silver"),
        Tabela("geracao_distribuida", "silver"),
        Tabela("usinas", "silver"),
    )
}
GRUPOS_SILVER = {
    "ibge": ("estados", "populacao_estados"),
    "ons": tuple(DATASETS_ONS),
    "clima": ("clima_diario",),
    "territorio": ("municipios", "contornos_uf", "populacao_municipios"),
    "aneel": tuple(DATASETS_ANEEL),
}
# A ordem importa: sensibilidade_clima lê energia_diaria; geracao_municipio lê usinas_mapa;
# geracao_uf lê geracao_municipio.
GOLD = (
    Tabela("energia_diaria", "gold"),
    Tabela("matriz_mensal", "gold"),
    Tabela("sensibilidade_clima", "gold"),
    Tabela("clima_capitais_mensal", "gold"),
    Tabela("usinas_mapa", "gold"),
    Tabela("geracao_municipio", "gold"),
    Tabela("geracao_uf", "gold"),
    Tabela("geracao_distribuida_anual", "gold"),
    Tabela("contornos_mapa", "gold"),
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


def ingerir_territorio(cfg: Config | None = None) -> dict:
    """Municípios, contornos (por UF e por município) e população municipal, do IBGE."""
    _, lake = _contexto(cfg)
    ingestao = carimbo_ingestao()
    lotes = {
        "municipios": ibge.todos_municipios(),
        "malha_uf": ibge.malha_brasil("UF"),
        "malha_municipios": ibge.malha_brasil("municipio"),
        "populacao_municipios": ibge.populacao_municipios(),
    }
    for nome, registros in lotes.items():
        lake.escrever_jsonl(f"bronze/ibge/{nome}/ingestao={ingestao}/dados.jsonl.gz", registros)
    resumo = {"ingestao": ingestao, **{nome: len(r) for nome, r in lotes.items()}}
    log.info("IBGE (território): %s", resumo)
    return resumo


def ingerir_aneel(conjunto: str, cfg: Config | None = None) -> dict:
    """Baixa um conjunto da ANEEL para um diretório temporário e grava no bronze o necessário.

    A geração distribuída entra agregada por município, sem CPF/CNPJ nem nome do titular;
    as usinas, só a partir de 1 MW. O arquivo baixado é apagado no fim, e um arquivo
    com a mesma versão (ETag) do último não é baixado de novo.
    """
    _, lake = _contexto(cfg)
    pacote, arquivo = DATASETS_ANEEL[conjunto]
    base = f"bronze/aneel/{conjunto}"
    manifesto = lake.ler_json(f"{base}/_manifesto.json") or {}
    url = aneel.url_do_arquivo(pacote, arquivo)
    versao = aneel.versao(url)
    if versao and manifesto.get("versao") == versao:
        resumo = {"conjunto": conjunto, "baixado": False, "referencia": manifesto["referencia"]}
        log.info("ANEEL: %s", resumo)
        return resumo

    consulta = (SQL / "bronze" / f"aneel_{conjunto}.sql").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="aneel_") as pasta:
        local = Path(pasta) / arquivo
        tamanho = aneel.baixar(url, local)
        con = duckdb.connect()
        con.execute(
            "CREATE TEMP TABLE saida AS "
            + consulta.replace("{arquivo}", sql_str(local.as_posix())).replace(
                "{potencia_minima}", str(USINA_POTENCIA_MINIMA_KW)
            )
        )
        linhas, referencia = con.execute(
            "SELECT count(*), max(try_cast(DatGeracaoConjuntoDados AS DATE)) FROM saida"
        ).fetchone()
        if not linhas:
            raise RuntimeError(f"Arquivo da ANEEL sem linhas aproveitáveis: {url}")
        parquet = Path(pasta) / "saida.parquet"
        destino = sql_str(parquet.as_posix())
        con.execute(f"COPY saida TO {destino} (FORMAT parquet, COMPRESSION zstd)")
        con.close()
        lake.escrever_bytes(f"{base}/referencia={referencia}/dados.parquet", parquet.read_bytes())
    manifesto = {
        "url": url,
        "versao": versao,
        "referencia": str(referencia),
        "bytes_baixados": tamanho,
        "linhas_gravadas": linhas,
        "ingerido_em": carimbo_ingestao(),
    }
    lake.escrever_json(f"{base}/_manifesto.json", manifesto)
    resumo = {
        "conjunto": conjunto,
        "baixado": True,
        "referencia": str(referencia),
        "linhas": linhas,
    }
    log.info("ANEEL: %s", resumo)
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
    con = lake.conectar(espacial=True)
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
    con = lake.conectar(espacial=True)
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
    con = lake.conectar(espacial=True)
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
    ingerir_territorio(cfg)
    construir_silver(GRUPOS_SILVER["territorio"], cfg)
    for conjunto in DATASETS_ANEEL:
        ingerir_aneel(conjunto, cfg)
    construir_silver(GRUPOS_SILVER["aneel"], cfg)
    validar("silver", cfg)
    construir_gold(cfg)
    validar("gold", cfg)
