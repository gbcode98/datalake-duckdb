"""IBGE: estados, capitais (nome e centroide) e população estimada por estado."""

from __future__ import annotations

from .. import http

LOCALIDADES = "https://servicodados.ibge.gov.br/api/v1/localidades"
MALHAS = "https://servicodados.ibge.gov.br/api/v3/malhas"
SIDRA = "https://apisidra.ibge.gov.br/values"


def estados() -> list[dict]:
    return http.get_json(f"{LOCALIDADES}/estados")


def municipios(codigos: list[int]) -> list[dict]:
    return http.get_json(f"{LOCALIDADES}/municipios/{'|'.join(map(str, codigos))}")


def metadados_municipio(codigo: int) -> dict:
    """Centroide e área do município. A API aceita um município por chamada."""
    (metadados,) = http.get_json(f"{MALHAS}/municipios/{codigo}/metadados")
    return metadados


def populacao_estados() -> list[dict]:
    """Tabela 6579 do SIDRA: população residente estimada, todos os anos, por UF.

    A primeira linha da resposta é o cabeçalho; ela fica no bronze como veio.
    """
    return http.get_json(f"{SIDRA}/t/6579/n3/all/v/9324/p/all")
