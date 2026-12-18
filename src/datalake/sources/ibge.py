"""IBGE: estados, municípios, contornos (malhas) e população estimada."""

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


def todos_municipios() -> list[dict]:
    """Todos os municípios, com UF e região, num formato plano (uma chave por campo)."""
    return http.get_json(f"{LOCALIDADES}/municipios", {"view": "nivelado"})


def malha_brasil(divisao: str) -> list[dict]:
    """Contornos do Brasil divididos por "UF" ou por "municipio", em GeoJSON.

    A qualidade mínima basta para mapa de painel: o país inteiro por município
    ocupa uns 3,6 MB. Devolve uma feição por item: código IBGE e geometria.
    """
    colecao = http.get_json(
        f"{MALHAS}/paises/BR",
        {"formato": "application/vnd.geo+json", "intrarregiao": divisao, "qualidade": "minima"},
    )
    return [
        {"codarea": f["properties"]["codarea"], "geometry": f["geometry"]}
        for f in colecao["features"]
    ]


def populacao_municipios() -> list[dict]:
    """Tabela 6579 do SIDRA no nível de município (N6), só o ano mais recente."""
    return http.get_json(f"{SIDRA}/t/6579/n6/all/v/9324/p/last")
