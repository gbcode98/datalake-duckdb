-- Carga de energia diária por subsistema (MW médios).
-- O ONS grava o código do subsistema com espaços à direita em alguns anos: trim().
SELECT
    trim(id_subsistema)             AS subsistema,
    din_instante::DATE              AS data,
    CAST(val_cargaenergiamwmed AS DOUBLE) AS carga_mwmed
FROM read_parquet(
    '{bronze}/ons/carga_diaria/*/*.parquet', union_by_name = true, hive_partitioning = false
)
WHERE val_cargaenergiamwmed IS NOT NULL
QUALIFY row_number() OVER (
    PARTITION BY trim(id_subsistema), din_instante::DATE ORDER BY din_instante DESC
) = 1
ORDER BY subsistema, data
