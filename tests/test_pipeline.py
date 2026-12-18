from dataclasses import replace
from datetime import date, timedelta

import pytest
from conftest import ANO, CARGA_BASE, DIAS, SUBSISTEMAS, populacao, temperatura

from datalake import pipeline, quality
from datalake.config import CAPITAIS, DATASETS_ANEEL, DATASETS_ONS
from datalake.lake import Lake

HOJE = date(ANO, 1, DIAS + 1)


def rodar(cfg):
    pipeline.preparar(cfg)
    pipeline.ingerir_ibge(cfg)
    pipeline.construir_silver(pipeline.GRUPOS_SILVER["ibge"], cfg)
    for dataset in DATASETS_ONS:
        pipeline.ingerir_ons(dataset, cfg)
    pipeline.construir_silver(pipeline.GRUPOS_SILVER["ons"], cfg)
    pipeline.ingerir_clima(cfg, hoje=HOJE)
    pipeline.construir_silver(pipeline.GRUPOS_SILVER["clima"], cfg)
    pipeline.ingerir_territorio(cfg)
    pipeline.construir_silver(pipeline.GRUPOS_SILVER["territorio"], cfg)
    for conjunto in DATASETS_ANEEL:
        pipeline.ingerir_aneel(conjunto, cfg)
    pipeline.construir_silver(pipeline.GRUPOS_SILVER["aneel"], cfg)
    pipeline.validar("silver", cfg)
    pipeline.construir_gold(cfg)
    pipeline.validar("gold", cfg)


@pytest.fixture
def lake(api, cfg):
    rodar(cfg)
    return Lake(cfg)


def consulta(lake, sql):
    con = lake.conectar()
    lake.registrar_views(con, "silver", pipeline.SILVER)
    lake.registrar_views(con, "gold", [t.nome for t in pipeline.GOLD])
    return con.execute(sql).fetchall()


def test_pipeline_gera_todas_as_tabelas(lake):
    contagens = dict(
        consulta(
            lake,
            """SELECT 'carga', count(*) FROM carga_diaria
               UNION ALL SELECT 'geracao', count(*) FROM geracao_horaria
               UNION ALL SELECT 'clima', count(*) FROM clima_diario
               UNION ALL SELECT 'energia', count(*) FROM energia_diaria
               UNION ALL SELECT 'matriz', count(*) FROM matriz_mensal
               UNION ALL SELECT 'capitais', count(*) FROM clima_capitais_mensal""",
        )
    )
    assert contagens == {
        "carga": 4 * DIAS,
        "geracao": 4 * DIAS * 24,  # as linhas do SIN ficam de fora
        "clima": len(CAPITAIS) * DIAS,
        "energia": 5 * DIAS,  # 4 subsistemas + SIN
        "matriz": 5 * 4,  # 5 recortes x 4 fontes, um mês
        "capitais": len(CAPITAIS),  # um mês por capital
    }


def test_codigo_do_subsistema_sem_espacos(lake):
    linhas = consulta(lake, "SELECT DISTINCT subsistema FROM carga_diaria ORDER BY 1")
    assert [s for (s,) in linhas] == sorted(SUBSISTEMAS)


def test_sin_soma_os_subsistemas(lake):
    ((carga,),) = consulta(
        lake,
        f"SELECT carga_mwmed FROM energia_diaria WHERE subsistema = 'SIN' "
        f"AND data = DATE '{ANO}-01-01'",
    )
    assert carga == pytest.approx(sum(CARGA_BASE.values()))


def test_geracao_negativa_vira_zero(lake):
    ((minimo, zeros),) = consulta(
        lake,
        "SELECT min(solar_mwmed), count(*) FILTER (solar_mwmed = 0) FROM geracao_horaria",
    )
    assert minimo == 0
    assert zeros == 4 * DIAS  # a hora 3 de cada dia veio negativa


def test_clima_ponderado_pela_populacao(lake):
    indices = [i for i, (_, sub) in enumerate(CAPITAIS.values()) if sub == "S"]
    esperado = sum(temperatura(i) * populacao(i) for i in indices) / sum(
        populacao(i) for i in indices
    )
    ((temp, capitais),) = consulta(
        lake,
        f"SELECT temp_media_c, capitais_com_clima FROM energia_diaria "
        f"WHERE subsistema = 'S' AND data = DATE '{ANO}-01-05'",
    )
    assert temp == pytest.approx(esperado, abs=0.01)
    assert capitais == len(indices)


def test_roraima_fica_fora_da_media_do_sin(lake):
    ((capitais,),) = consulta(
        lake,
        f"SELECT capitais_com_clima FROM energia_diaria WHERE subsistema = 'SIN' "
        f"AND data = DATE '{ANO}-01-05'",
    )
    assert capitais == sum(1 for _, sub in CAPITAIS.values() if sub)


def test_ons_so_baixa_arquivo_que_mudou(lake, api, cfg):
    api.chamadas.clear()
    resumo = pipeline.ingerir_ons("carga_diaria", cfg)
    assert resumo["sem_mudanca"] == [ANO] and resumo["baixados"] == []
    assert not [c for c in api.chamadas if c.startswith("GET")]

    api.etag = "v2"  # o ONS publicou uma versão nova
    resumo = pipeline.ingerir_ons("carga_diaria", cfg)
    assert resumo["baixados"] == [ANO]


def test_clima_incremental_busca_so_dias_recentes(lake, cfg):
    cfg = replace(cfg, clima_dias_reprocessar=3)
    resumo = pipeline.ingerir_clima(cfg, hoje=HOJE + timedelta(days=5))
    ultimo_dia = date(ANO, 1, DIAS)
    assert resumo["inicio"] == (ultimo_dia - timedelta(days=3)).isoformat()
    assert resumo["fim"] == (HOJE + timedelta(days=4)).isoformat()


def test_qualidade_barra_dado_ruim(lake, cfg):
    con = lake.conectar()
    lake.registrar_views(con, "silver", ["carga_diaria"])
    lake.gravar_tabela(
        con,
        "SELECT subsistema, data, -1.0 AS carga_mwmed FROM carga_diaria",
        "silver",
        "carga_diaria",
    )
    with pytest.raises(quality.FalhaDeQualidade, match="carga positiva"):
        pipeline.validar("silver", cfg)
    assert lake.tem_arquivos("qualidade/silver")
