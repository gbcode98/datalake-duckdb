-- Um registro por subsistema e dia, mais o SIN inteiro: carga, geração por fonte,
-- reservatórios e clima médio ponderado pela população dos estados atendidos.
WITH geracao AS (
    SELECT
        subsistema,
        instante::DATE          AS data,
        avg(hidraulica_mwmed)   AS hidraulica_mwmed,
        avg(termica_mwmed)      AS termica_mwmed,
        avg(eolica_mwmed)       AS eolica_mwmed,
        avg(solar_mwmed)        AS solar_mwmed
    FROM geracao_horaria
    GROUP BY ALL
),
por_subsistema AS (
    SELECT
        c.subsistema, c.data, c.carga_mwmed,
        g.hidraulica_mwmed, g.termica_mwmed, g.eolica_mwmed, g.solar_mwmed,
        r.ear_mwmes, r.ear_max_mwmes
    FROM carga_diaria AS c
    LEFT JOIN geracao AS g USING (subsistema, data)
    LEFT JOIN reservatorios_diario AS r USING (subsistema, data)
),
energia AS (
    SELECT * FROM por_subsistema
    UNION ALL BY NAME
    SELECT
        'SIN' AS subsistema, data,
        sum(carga_mwmed)        AS carga_mwmed,
        sum(hidraulica_mwmed)   AS hidraulica_mwmed,
        sum(termica_mwmed)      AS termica_mwmed,
        sum(eolica_mwmed)       AS eolica_mwmed,
        sum(solar_mwmed)        AS solar_mwmed,
        sum(ear_mwmes)          AS ear_mwmes,
        sum(ear_max_mwmes)      AS ear_max_mwmes
    FROM por_subsistema
    GROUP BY data
    HAVING count(*) = 4  -- só dias com os quatro subsistemas
),
clima_estado AS (
    -- ASOF JOIN: usa a estimativa de população mais recente até o ano do dia
    -- (o IBGE não publicou estimativas em todos os anos).
    SELECT e.subsistema, c.*, p.populacao
    FROM clima_diario AS c
    JOIN estados AS e ON e.cod_ibge_capital = c.cod_ibge
    ASOF JOIN populacao_estados AS p ON p.cod_uf = e.cod_uf AND year(c.data) >= p.ano
    WHERE e.subsistema IS NOT NULL
),
clima AS (
    SELECT
        CASE WHEN GROUPING(subsistema) = 1 THEN 'SIN' ELSE subsistema END AS subsistema,
        data,
        weighted_avg(temp_media_c, populacao)   AS temp_media_c,
        weighted_avg(temp_max_c, populacao)     AS temp_max_c,
        weighted_avg(chuva_mm, populacao)       AS chuva_mm,
        weighted_avg(radiacao_mj_m2, populacao) AS radiacao_mj_m2,
        count(*)                                AS capitais_com_clima
    FROM clima_estado
    GROUP BY GROUPING SETS ((subsistema, data), (data))
)
SELECT
    en.subsistema,
    en.data,
    year(en.data)                                   AS ano,
    isodow(en.data) >= 6                            AS fim_de_semana,
    round(en.carga_mwmed, 1)                        AS carga_mwmed,
    round(en.hidraulica_mwmed, 1)                   AS hidraulica_mwmed,
    round(en.termica_mwmed, 1)                      AS termica_mwmed,
    round(en.eolica_mwmed, 1)                       AS eolica_mwmed,
    round(en.solar_mwmed, 1)                        AS solar_mwmed,
    round(
        (en.hidraulica_mwmed + en.eolica_mwmed + en.solar_mwmed)
        / nullif(en.hidraulica_mwmed + en.termica_mwmed + en.eolica_mwmed + en.solar_mwmed, 0),
        4
    )                                               AS participacao_hidro_eolica_solar,
    round(100 * en.ear_mwmes / nullif(en.ear_max_mwmes, 0), 2) AS ear_percentual,
    round(cl.temp_media_c, 2)                       AS temp_media_c,
    round(cl.temp_max_c, 2)                         AS temp_max_c,
    round(cl.chuva_mm, 2)                           AS chuva_mm,
    round(cl.radiacao_mj_m2, 2)                     AS radiacao_mj_m2,
    cl.capitais_com_clima
FROM energia AS en
LEFT JOIN clima AS cl USING (subsistema, data)
ORDER BY en.subsistema, en.data
