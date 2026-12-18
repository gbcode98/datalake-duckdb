"""Linha de comando: roda o pipeline sem Airflow e consulta o lake com SQL.

datalake executar                  # pipeline completo
datalake ingerir ons --dataset carga_diaria
datalake ingerir aneel --dataset usinas
datalake silver carga_diaria geracao_horaria
datalake gold
datalake validar silver
datalake consultar "SELECT * FROM sensibilidade_clima"
"""

from __future__ import annotations

import argparse
import logging
import sys

from . import pipeline
from .config import DATASETS_ANEEL, DATASETS_ONS, Config
from .lake import Lake


def _consultar(sql: str) -> None:
    cfg = Config.from_env()
    lake = Lake(cfg)
    con = lake.conectar()
    for camada, tabelas in (("silver", pipeline.SILVER), ("gold", [t.nome for t in pipeline.GOLD])):
        existentes = [t for t in tabelas if lake.tem_arquivos(f"{camada}/{t}")]
        lake.registrar_views(con, camada, existentes)
    con.sql(sql).show(max_rows=50, max_width=200)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="datalake", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("executar", help="roda o pipeline inteiro")
    ingerir = sub.add_parser("ingerir", help="baixa uma fonte para o bronze")
    ingerir.add_argument("fonte", choices=["ibge", "ons", "clima", "territorio", "aneel"])
    ingerir.add_argument(
        "--dataset",
        choices=[*DATASETS_ONS, *DATASETS_ANEEL],
        action="append",
        help="conjunto do ONS ou da ANEEL (padrão: todos os da fonte)",
    )
    silver = sub.add_parser("silver", help="reconstrói tabelas da camada silver")
    silver.add_argument("tabelas", nargs="*", help=f"padrão: todas ({', '.join(pipeline.SILVER)})")
    sub.add_parser("gold", help="reconstrói a camada gold")
    validar = sub.add_parser("validar", help="roda as checagens de qualidade")
    validar.add_argument("camada", choices=["silver", "gold"])
    consultar = sub.add_parser("consultar", help="consulta silver e gold com SQL (DuckDB)")
    consultar.add_argument("sql")

    args = parser.parse_args(argv)
    if args.comando == "silver" and (desconhecidas := set(args.tabelas) - set(pipeline.SILVER)):
        parser.error(f"tabelas desconhecidas: {', '.join(sorted(desconhecidas))}")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.comando == "executar":
        pipeline.executar_tudo()
    elif args.comando == "ingerir":
        if args.fonte == "ibge":
            pipeline.ingerir_ibge()
        elif args.fonte == "clima":
            pipeline.ingerir_clima()
        elif args.fonte == "territorio":
            pipeline.ingerir_territorio()
        else:
            conjuntos = DATASETS_ONS if args.fonte == "ons" else DATASETS_ANEEL
            escolhidos = args.dataset or list(conjuntos)
            if desconhecidos := set(escolhidos) - set(conjuntos):
                parser.error(f"--dataset inválido para {args.fonte}: {', '.join(desconhecidos)}")
            for dataset in escolhidos:
                if args.fonte == "ons":
                    pipeline.ingerir_ons(dataset)
                else:
                    pipeline.ingerir_aneel(dataset)
    elif args.comando == "silver":
        pipeline.construir_silver(args.tabelas or list(pipeline.SILVER))
    elif args.comando == "gold":
        pipeline.construir_gold()
    elif args.comando == "validar":
        pipeline.validar(args.camada)
    elif args.comando == "consultar":
        _consultar(args.sql)
    return 0


if __name__ == "__main__":
    sys.exit(main())
