-- Geração mensal por fonte (GWh) e participação de cada fonte no mês.
WITH horaria AS (
    SELECT
        subsistema, instante,
        hidraulica_mwmed AS hidraulica, termica_mwmed AS termica,
        eolica_mwmed AS eolica, solar_mwmed AS solar
    FROM geracao_horaria
    UNION ALL
    SELECT
        'SIN', instante,
        sum(hidraulica_mwmed), sum(termica_mwmed), sum(eolica_mwmed), sum(solar_mwmed)
    FROM geracao_horaria
    GROUP BY instante
),
longa AS (
    UNPIVOT horaria
    ON hidraulica, termica, eolica, solar
    INTO NAME fonte VALUE mwmed
)
SELECT
    subsistema,
    date_trunc('month', instante)::DATE                 AS mes,
    fonte,
    round(sum(mwmed) / 1000, 3)                         AS geracao_gwh,
    round(
        sum(mwmed) / sum(sum(mwmed)) OVER (PARTITION BY subsistema, date_trunc('month', instante)),
        4
    )                                                   AS participacao,
    count(*)                                            AS horas
FROM longa
GROUP BY subsistema, date_trunc('month', instante), fonte
ORDER BY subsistema, mes, fonte
