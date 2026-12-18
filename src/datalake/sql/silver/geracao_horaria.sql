-- Balanço horário por subsistema: geração por fonte, carga e intercâmbio (MW médios).
-- O ONS publicou o arquivo de 2022 com os números como texto: o CAST unifica os anos
-- (e falha alto se algum valor não for número). As linhas do SIN são descartadas
-- (o total é recalculado no gold) e geração negativa (ruído de medição) vira zero.
WITH bruto AS (
    SELECT
        trim(id_subsistema)                 AS subsistema,
        din_instante                        AS instante,
        CAST(val_gerhidraulica AS DOUBLE)   AS hidraulica,
        CAST(val_gertermica AS DOUBLE)      AS termica,
        CAST(val_gereolica AS DOUBLE)       AS eolica,
        CAST(val_gersolar AS DOUBLE)        AS solar,
        CAST(val_carga AS DOUBLE)           AS carga,
        CAST(val_intercambio AS DOUBLE)     AS intercambio
    FROM read_parquet(
        '{bronze}/ons/geracao_horaria/*/*.parquet', union_by_name = true, hive_partitioning = false
    )
    WHERE trim(id_subsistema) <> 'SIN'
)
SELECT
    subsistema,
    instante,
    year(instante)                                  AS ano,
    CASE WHEN hidraulica < 0 THEN 0 ELSE hidraulica END AS hidraulica_mwmed,
    CASE WHEN termica < 0 THEN 0 ELSE termica END   AS termica_mwmed,
    CASE WHEN eolica < 0 THEN 0 ELSE eolica END     AS eolica_mwmed,
    CASE WHEN solar < 0 THEN 0 ELSE solar END       AS solar_mwmed,
    carga                                           AS carga_mwmed,
    intercambio                                     AS intercambio_mwmed
FROM bruto
QUALIFY row_number() OVER (PARTITION BY subsistema, instante ORDER BY carga) = 1
ORDER BY subsistema, instante
