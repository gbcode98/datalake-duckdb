-- Geração por município: micro e minigeração distribuída (ANEEL) e usinas a partir de 1 MW,
-- com a população mais recente do IBGE para comparar municípios de tamanhos diferentes.
WITH gd AS (
    SELECT
        cod_municipio,
        sum(instalacoes)                                        AS instalacoes,
        sum(potencia_kw)                                        AS kw,
        sum(potencia_kw) FILTER (WHERE fonte = 'solar')         AS kw_solar,
        sum(potencia_kw) FILTER (WHERE classe = 'Residencial')  AS kw_residencial,
        max(referencia)                                         AS referencia
    FROM geracao_distribuida
    GROUP BY cod_municipio
),
grandes AS (
    SELECT
        cod_municipio,
        count(*) FILTER (WHERE fase = 'operacao')               AS operacao,
        sum(potencia_mw) FILTER (WHERE fase = 'operacao')       AS mw_operacao,
        sum(potencia_mw) FILTER (WHERE fase <> 'operacao')      AS mw_previstas
    FROM usinas_mapa
    WHERE cod_municipio IS NOT NULL
    GROUP BY cod_municipio
),
pop AS (
    SELECT cod_municipio, populacao, ano
    FROM populacao_municipios
    QUALIFY row_number() OVER (PARTITION BY cod_municipio ORDER BY ano DESC) = 1
)
SELECT
    m.cod_municipio,
    m.municipio,
    m.cod_uf,
    m.uf,
    m.regiao,
    p.populacao,
    p.ano                                                       AS ano_populacao,
    m.area_km2,
    m.latitude,
    m.longitude,
    coalesce(gd.instalacoes, 0)::BIGINT                         AS gd_instalacoes,
    round(coalesce(gd.kw, 0) / 1000, 3)                         AS gd_mw,
    round(1000 * coalesce(gd.kw, 0) / p.populacao, 1)           AS gd_kw_por_mil_hab,
    round(gd.kw_solar / nullif(gd.kw, 0), 4)                    AS gd_participacao_solar,
    round(gd.kw_residencial / nullif(gd.kw, 0), 4)              AS gd_participacao_residencial,
    coalesce(g.operacao, 0)                                     AS usinas_operacao,
    round(coalesce(g.mw_operacao, 0), 1)                        AS usinas_mw_operacao,
    round(coalesce(g.mw_previstas, 0), 1)                       AS usinas_mw_previstas,
    gd.referencia                                               AS referencia_aneel
FROM municipios AS m
LEFT JOIN gd USING (cod_municipio)
LEFT JOIN grandes AS g USING (cod_municipio)
LEFT JOIN pop AS p USING (cod_municipio)
ORDER BY m.cod_municipio
