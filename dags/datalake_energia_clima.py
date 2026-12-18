"""
### Data lake de energia e clima

Todo dia, depois que o ONS publica os dados do dia anterior:

1. **bronze**: baixa as fontes (ONS, IBGE, Open-Meteo e ANEEL). A geração distribuída
   da ANEEL entra agregada por município, sem dados pessoais;
2. **silver**: limpa, tipa e deduplica com DuckDB;
3. **qualidade**: checagens em SQL; erro interrompe o pipeline;
4. **gold**: tabelas prontas para análise, lidas pelo painel.

As funções ficam no pacote `datalake` (`src/datalake`); esta DAG só organiza a ordem.
"""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.sdk import dag, task

from datalake.config import DATASETS_ANEEL, DATASETS_ONS


@dag(
    dag_id="datalake_energia_clima",
    description="ONS + IBGE + Open-Meteo + ANEEL -> bronze, silver e gold no S3, com DuckDB",
    # O ONS atualiza os arquivos por volta do meio-dia (horário de Brasília).
    schedule="0 14 * * *",
    start_date=pendulum.datetime(2026, 1, 1, tz="America/Sao_Paulo"),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=False,
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
        "execution_timeout": timedelta(minutes=30),
    },
    tags=["datalake", "duckdb", "energia", "clima", "geo"],
    doc_md=__doc__,
)
def datalake_energia_clima():
    # Os imports pesados (DuckDB, pyarrow) ficam dentro das tarefas para o
    # processador de DAGs ler este arquivo rápido.

    @task
    def preparar_lake() -> str:
        from datalake import pipeline

        return pipeline.preparar()

    @task
    def ingerir_ibge() -> dict:
        from datalake import pipeline

        return pipeline.ingerir_ibge()

    @task
    def ingerir_ons(dataset: str) -> dict:
        from datalake import pipeline

        return pipeline.ingerir_ons(dataset)

    @task
    def ingerir_territorio() -> dict:
        from datalake import pipeline

        return pipeline.ingerir_territorio()

    @task
    def ingerir_aneel(conjunto: str) -> dict:
        from datalake import pipeline

        return pipeline.ingerir_aneel(conjunto)

    @task
    def ingerir_clima() -> dict:
        from datalake import pipeline

        return pipeline.ingerir_clima()

    @task
    def silver(grupo: str) -> dict:
        from datalake import pipeline

        return pipeline.construir_silver(pipeline.GRUPOS_SILVER[grupo])

    @task
    def validar(camada: str) -> list[dict]:
        from datalake import pipeline

        return pipeline.validar(camada)

    @task
    def construir_gold() -> dict:
        from datalake import pipeline

        return pipeline.construir_gold()

    lake = preparar_lake()

    # IBGE primeiro: o clima precisa das coordenadas das capitais.
    silver_ibge = silver.override(task_id="silver_ibge")("ibge")
    lake >> ingerir_ibge() >> silver_ibge

    ons = ingerir_ons.expand(dataset=list(DATASETS_ONS))
    silver_ons = silver.override(task_id="silver_ons")("ons")
    lake >> ons >> silver_ons

    silver_clima = silver.override(task_id="silver_clima")("clima")
    silver_ibge >> ingerir_clima() >> silver_clima

    silver_territorio = silver.override(task_id="silver_territorio")("territorio")
    lake >> ingerir_territorio() >> silver_territorio

    aneel = ingerir_aneel.expand(conjunto=list(DATASETS_ANEEL))
    silver_aneel = silver.override(task_id="silver_aneel")("aneel")
    lake >> aneel >> silver_aneel

    validar_silver = validar.override(task_id="validar_silver")("silver")
    validar_gold = validar.override(task_id="validar_gold")("gold")
    silvers = [silver_ibge, silver_ons, silver_clima, silver_territorio, silver_aneel]
    silvers >> validar_silver >> construir_gold() >> validar_gold


datalake_energia_clima()
