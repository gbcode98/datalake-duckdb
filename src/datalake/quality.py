"""Checagens de qualidade em SQL.

Cada checagem devolve o número de problemas encontrados. Problema em checagem
de severidade "erro" interrompe o pipeline antes que dado ruim chegue ao gold
(ou ao painel); "aviso" só fica registrado.
"""

from __future__ import annotations

from dataclasses import dataclass

import duckdb


class FalhaDeQualidade(RuntimeError):
    pass


@dataclass(frozen=True)
class Checagem:
    nome: str
    camada: str
    sql: str
    severidade: str = "erro"


def _duplicadas(tabela: str, chave: str) -> str:
    return f"SELECT count(*) - count(DISTINCT ({chave})) FROM {tabela}"


CHECAGENS = [
    # ---------------------------------------------------------------- silver
    Checagem(
        "estados: 27 unidades da federação", "silver", "SELECT abs(count(*) - 27) FROM estados"
    ),
    Checagem(
        "estados: toda capital tem nome e centroide",
        "silver",
        "SELECT count(*) FROM estados WHERE capital IS NULL OR latitude IS NULL",
    ),
    Checagem(
        "populacao_estados: chave única (UF, ano)",
        "silver",
        _duplicadas("populacao_estados", "cod_uf, ano"),
    ),
    Checagem(
        "populacao_estados: valores positivos",
        "silver",
        "SELECT count(*) FROM populacao_estados WHERE populacao <= 0",
    ),
    Checagem(
        "carga_diaria: chave única (subsistema, data)",
        "silver",
        _duplicadas("carga_diaria", "subsistema, data"),
    ),
    Checagem(
        "carga_diaria: só subsistemas conhecidos",
        "silver",
        "SELECT count(*) FROM carga_diaria WHERE subsistema NOT IN ('N', 'NE', 'S', 'SE')",
    ),
    Checagem(
        "carga_diaria: carga positiva",
        "silver",
        "SELECT count(*) FROM carga_diaria WHERE carga_mwmed <= 0",
    ),
    Checagem(
        "carga_diaria: dado dos últimos 7 dias",
        "silver",
        "SELECT CASE WHEN max(data) >= current_date - 7 THEN 0 ELSE 1 END FROM carga_diaria",
        "aviso",
    ),
    Checagem(
        "geracao_horaria: chave única (subsistema, instante)",
        "silver",
        _duplicadas("geracao_horaria", "subsistema, instante"),
    ),
    Checagem(
        "geracao_horaria: nenhuma geração negativa",
        "silver",
        """SELECT count(*) FROM geracao_horaria
                WHERE least(hidraulica_mwmed, termica_mwmed, eolica_mwmed, solar_mwmed) < 0""",
    ),
    Checagem(
        "geracao_horaria: carga horária confere com a carga diária (1%)",
        "silver",
        """SELECT count(*)
                FROM (SELECT subsistema, instante::DATE AS data, avg(carga_mwmed) AS carga
                      FROM geracao_horaria GROUP BY ALL) AS h
                JOIN carga_diaria AS d USING (subsistema, data)
                WHERE abs(h.carga - d.carga_mwmed) / d.carga_mwmed > 0.01""",
    ),
    Checagem(
        "reservatorios_diario: chave única (subsistema, data)",
        "silver",
        _duplicadas("reservatorios_diario", "subsistema, data"),
    ),
    Checagem(
        "reservatorios_diario: percentual entre 0 e 100",
        "silver",
        """SELECT count(*) FROM reservatorios_diario
                WHERE ear_percentual NOT BETWEEN 0 AND 100""",
    ),
    Checagem(
        "reservatorios_diario: percentual confere com EAR / EAR máxima",
        "silver",
        """SELECT count(*) FROM reservatorios_diario
                WHERE abs(100 * ear_mwmes / ear_max_mwmes - ear_percentual) > 0.5""",
    ),
    Checagem(
        "clima_diario: chave única (capital, data)",
        "silver",
        _duplicadas("clima_diario", "cod_ibge, data"),
    ),
    Checagem(
        "clima_diario: temperaturas plausíveis",
        "silver",
        """SELECT count(*) FROM clima_diario
                WHERE temp_min_c < -15 OR temp_max_c > 50 OR temp_min_c > temp_max_c""",
    ),
    Checagem(
        "clima_diario: chuva e radiação não negativas",
        "silver",
        "SELECT count(*) FROM clima_diario WHERE chuva_mm < 0 OR radiacao_mj_m2 < 0",
    ),
    Checagem(
        "clima_diario: toda capital tem série",
        "silver",
        """SELECT count(*) FROM estados AS e
                WHERE NOT EXISTS (SELECT 1 FROM clima_diario AS c
                                  WHERE c.cod_ibge = e.cod_ibge_capital)""",
    ),
    # ------------------------------------------------------------ território
    Checagem(
        "municipios: chave única (município)",
        "silver",
        _duplicadas("municipios", "cod_municipio"),
    ),
    Checagem(
        # Cadastro e população vêm de APIs diferentes: um download cortado aparece aqui.
        "municipios: cadastro e população do IBGE têm os mesmos municípios",
        "silver",
        """SELECT count(*) FROM municipios AS m
           FULL JOIN (SELECT DISTINCT cod_municipio FROM populacao_municipios) AS p
             USING (cod_municipio)
           WHERE m.municipio IS NULL OR p.cod_municipio IS NULL""",
    ),
    Checagem(
        # A malha do IBGE é atualizada depois da criação de municípios novos.
        "municipios: no máximo 5 sem contorno",
        "silver",
        "SELECT greatest(0, count(*) FILTER (WHERE geometria IS NULL) - 5) FROM municipios",
    ),
    Checagem(
        # O mapa do painel só desenha polígonos.
        "municipios e contornos_uf: contornos são polígonos válidos",
        "silver",
        """SELECT count(*) FROM (
               SELECT geometria FROM municipios WHERE geometria IS NOT NULL
               UNION ALL SELECT geometria FROM contornos_uf
           ) WHERE ST_GeometryType(geometria) NOT IN ('POLYGON', 'MULTIPOLYGON')
                OR NOT ST_IsValid(geometria)""",
    ),
    Checagem(
        "municipios: soma das áreas confere com a dos estados (1%)",
        "silver",
        """SELECT CASE WHEN abs(m.area - u.area) <= 0.01 * u.area THEN 0 ELSE 1 END
           FROM (SELECT sum(area_km2) AS area FROM municipios) AS m,
                (SELECT sum(area_km2) AS area FROM contornos_uf) AS u""",
    ),
    Checagem(
        "contornos_uf: 27 unidades da federação",
        "silver",
        "SELECT abs(count(DISTINCT cod_uf) - 27) FROM contornos_uf",
    ),
    Checagem(
        "populacao_municipios: chave única (município, ano)",
        "silver",
        _duplicadas("populacao_municipios", "cod_municipio, ano"),
    ),
    Checagem(
        "populacao_municipios: valores positivos",
        "silver",
        "SELECT count(*) FROM populacao_municipios WHERE populacao <= 0",
    ),
    # ----------------------------------------------------------------- ANEEL
    Checagem(
        "geracao_distribuida: todo município existe no IBGE",
        "silver",
        """SELECT count(DISTINCT cod_municipio) FROM geracao_distribuida
           WHERE cod_municipio NOT IN (SELECT cod_municipio FROM municipios)""",
    ),
    Checagem(
        "geracao_distribuida: potência e instalações positivas",
        "silver",
        "SELECT count(*) FROM geracao_distribuida WHERE potencia_kw <= 0 OR instalacoes <= 0",
    ),
    Checagem(
        "usinas: chave única (CEG)",
        "silver",
        _duplicadas("usinas", "ceg"),
    ),
    Checagem(
        # Garante que nenhuma microusina cadastrada no nome de pessoa física entrou.
        "usinas: só a partir de 1 MW outorgado",
        "silver",
        "SELECT count(*) FROM usinas WHERE outorgada_kw IS NULL OR outorgada_kw < 1000",
    ),
    Checagem(
        "usinas: coordenadas dentro do Brasil",
        "silver",
        """SELECT count(*) FROM usinas
           WHERE latitude NOT BETWEEN -34 AND 6 OR longitude NOT BETWEEN -74.5 AND -28""",
        severidade="aviso",
    ),
    # ------------------------------------------------------------------ gold
    Checagem(
        "energia_diaria: nenhum dia faltando",
        "gold",
        """SELECT coalesce(sum(esperado - dias), 0) FROM (
                    SELECT count(*) AS dias,
                           date_diff('day', min(data), max(data)) + 1 AS esperado
                    FROM energia_diaria GROUP BY subsistema)""",
    ),
    Checagem(
        "energia_diaria: participação entre 0 e 1",
        "gold",
        """SELECT count(*) FROM energia_diaria
                WHERE participacao_hidro_eolica_solar NOT BETWEEN 0 AND 1""",
    ),
    Checagem(
        "energia_diaria: clima disponível nos dias com energia",
        "gold",
        "SELECT count(*) FROM energia_diaria WHERE temp_media_c IS NULL",
        "aviso",
    ),
    Checagem(
        "clima_capitais_mensal: chave única (capital, mês)",
        "gold",
        _duplicadas("clima_capitais_mensal", "cod_ibge, mes"),
    ),
    Checagem(
        "matriz_mensal: participações do mês somam 100%",
        "gold",
        """SELECT count(*) FROM (
                    SELECT sum(participacao) AS total FROM matriz_mensal GROUP BY subsistema, mes)
                WHERE abs(total - 1) > 0.001""",
    ),
    Checagem(
        "usinas_mapa: ao menos 99% das usinas com município",
        "gold",
        """SELECT greatest(0, count(*) FILTER (WHERE cod_municipio IS NULL) - count(*) // 100)
           FROM usinas_mapa""",
        severidade="aviso",
    ),
    Checagem(
        "geracao_municipio: chave única (município)",
        "gold",
        _duplicadas("geracao_municipio", "cod_municipio"),
    ),
    Checagem(
        "geracao_municipio: geração distribuída confere com a silver",
        "gold",
        """SELECT CASE WHEN abs(g.kw - s.kw) <= 0.0001 * s.kw + 1 THEN 0 ELSE 1 END
           FROM (SELECT sum(gd_mw) * 1000 AS kw FROM geracao_municipio) AS g,
                (SELECT sum(potencia_kw) AS kw FROM geracao_distribuida) AS s""",
    ),
    Checagem(
        "geracao_uf: 27 unidades da federação",
        "gold",
        "SELECT abs(count(*) - 27) FROM geracao_uf",
    ),
    Checagem(
        "contornos_mapa: toda UF tem contorno",
        "gold",
        "SELECT abs(count(*) FILTER (WHERE nivel = 'uf') - 27) FROM contornos_mapa",
    ),
]


def executar(con: duckdb.DuckDBPyConnection, camada: str) -> list[dict]:
    resultados = []
    for checagem in (c for c in CHECAGENS if c.camada == camada):
        problemas = con.execute(checagem.sql).fetchone()[0] or 0
        resultados.append(
            {
                "checagem": checagem.nome,
                "camada": checagem.camada,
                "severidade": checagem.severidade,
                "problemas": int(problemas),
                "ok": problemas == 0,
            }
        )
    return resultados


def exigir_aprovacao(resultados: list[dict]) -> None:
    falhas = [r for r in resultados if not r["ok"] and r["severidade"] == "erro"]
    if falhas:
        detalhes = "; ".join(f"{r['checagem']} ({r['problemas']})" for r in falhas)
        raise FalhaDeQualidade(f"{len(falhas)} checagem(ns) falharam: {detalhes}")
