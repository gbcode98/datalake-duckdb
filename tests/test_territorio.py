"""Território (IBGE) e geração (ANEEL): contornos, privacidade e localização das usinas."""

import json

import duckdb
import pytest
from conftest import GD_KW_CAPITAL, GD_KW_INTERIOR, cod_interior, populacao_municipio
from test_pipeline import consulta, rodar

from datalake import pipeline
from datalake.config import CAPITAIS
from datalake.lake import Lake

UFS = list(CAPITAIS)


@pytest.fixture
def lake(api, cfg):
    rodar(cfg)
    return Lake(cfg)


def _bronze(lake, conjunto: str) -> duckdb.DuckDBPyRelation:
    con = duckdb.connect()
    return con.sql(f"SELECT * FROM read_parquet('{lake.uri('bronze', 'aneel', conjunto)}/*/*')")


def test_geracao_distribuida_entra_no_lake_sem_dados_pessoais(lake):
    bronze = _bronze(lake, "geracao_distribuida")
    assert not {"NumCPFCNPJ", "NomTitularEmpreendimento", "CodCEP"} & set(bronze.columns)
    texto = " ".join(str(v) for linha in bronze.fetchall() for v in linha)
    assert "Fulano" not in texto and "123.456.789" not in texto
    # 16 instalações por UF viram 4 linhas: agregado por município, fonte, classe e ano.
    assert len(bronze.fetchall()) == 4 * len(CAPITAIS)


def test_microusina_de_pessoa_fisica_nao_entra(lake):
    texto = " ".join(str(v) for linha in _bronze(lake, "usinas").fetchall() for v in linha)
    assert "Maria da Silva" not in texto
    ((total, menores),) = consulta(
        lake, "SELECT count(*), count(*) FILTER (WHERE outorgada_kw < 1000) FROM usinas"
    )
    assert (total, menores) == (4, 0)  # a usina repetida conta uma vez


def test_usina_repetida_fica_com_a_vigencia_mais_recente(lake):
    ((potencia,),) = consulta(lake, "SELECT potencia_kw FROM usinas WHERE nome = 'Usina Rio Azul'")
    assert potencia == 98000  # fiscalizada da vigência de 2020, não a de 2010


def test_usinas_localizadas_pelo_ponto_ou_pelo_cadastro(lake):
    linhas = consulta(
        lake,
        "SELECT nome, cod_municipio, localizacao, fase, potencia_mw FROM usinas_mapa ORDER BY nome",
    )
    assert linhas == [
        ("Parque Vento Forte", cod_interior(UFS[1]), "coordenada", "construcao", 50.0),
        ("Termo Sem Coordenada", cod_interior(UFS[3]), "centro do município", "operacao", 20.0),
        ("Termo do Porto", CAPITAIS[UFS[4]][0], "cadastro", "operacao", 30.0),
        ("Usina Rio Azul", CAPITAIS[UFS[0]][0], "coordenada", "operacao", 98.0),
    ]


def test_geracao_por_municipio_e_por_habitante(lake):
    linhas = consulta(
        lake,
        f"""SELECT cod_municipio, gd_mw, gd_kw_por_mil_hab, gd_instalacoes, usinas_mw_operacao
            FROM geracao_municipio WHERE uf = '{UFS[0]}' ORDER BY cod_municipio""",
    )
    pop_capital = populacao_municipio(0, capital=True)
    pop_interior = populacao_municipio(0, capital=False)
    assert linhas == [
        (
            CAPITAIS[UFS[0]][0],
            GD_KW_CAPITAL / 1000,
            pytest.approx(round(1000 * GD_KW_CAPITAL / pop_capital, 1)),
            12,
            98.0,
        ),
        (
            cod_interior(UFS[0]),
            GD_KW_INTERIOR / 1000,
            pytest.approx(round(1000 * GD_KW_INTERIOR / pop_interior, 1)),
            4,
            0.0,
        ),
    ]


def test_geracao_por_uf_soma_os_municipios(lake):
    ((ufs, mw, previstas),) = consulta(
        lake, "SELECT count(*), sum(gd_mw), sum(usinas_mw_previstas) FROM geracao_uf"
    )
    assert ufs == len(CAPITAIS)
    assert mw == pytest.approx(len(CAPITAIS) * (GD_KW_CAPITAL + GD_KW_INTERIOR) / 1000)
    assert previstas == 50.0


def test_ano_sem_data_fica_fora_da_serie_anual(lake):
    linhas = consulta(
        lake,
        "SELECT ano, sum(instalacoes) FROM geracao_distribuida_anual GROUP BY ano ORDER BY ano",
    )
    n = len(CAPITAIS)
    assert linhas == [(2023, 3 * n), (2024, 10 * n), (2025, 2 * n)]  # 1900 = sem data


def test_area_e_contornos_prontos_para_o_mapa(lake):
    ((area_mun, area_uf),) = consulta(
        lake,
        "SELECT (SELECT sum(area_km2) FROM municipios), (SELECT sum(area_km2) FROM contornos_uf)",
    )
    assert area_mun == pytest.approx(area_uf, rel=0.001)
    linhas = consulta(lake, "SELECT nivel, codigo, geojson FROM contornos_mapa")
    assert sum(1 for nivel, *_ in linhas if nivel == "uf") == len(CAPITAIS)
    assert sum(1 for nivel, *_ in linhas if nivel == "municipio") == 2 * len(CAPITAIS)
    tipos = {json.loads(geojson)["type"] for *_, geojson in linhas}
    assert tipos == {"Polygon", "MultiPolygon"}


def test_aneel_so_baixa_versao_nova(lake, api, cfg):
    api.chamadas.clear()
    resumo = pipeline.ingerir_aneel("geracao_distribuida", cfg)
    assert resumo["baixado"] is False
    assert not [c for c in api.chamadas if c.startswith("GET")]

    api.etag = "v2"  # a ANEEL publicou o arquivo do dia
    assert pipeline.ingerir_aneel("geracao_distribuida", cfg)["baixado"] is True
