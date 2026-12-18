-- Energia armazenada (EAR) nos reservatórios de cada subsistema, por dia.
SELECT
    trim(id_subsistema)                         AS subsistema,
    CAST(ear_data AS DATE)                      AS data,
    CAST(ear_max_subsistema AS DOUBLE)              AS ear_max_mwmes,
    CAST(ear_verif_subsistema_mwmes AS DOUBLE)      AS ear_mwmes,
    CAST(ear_verif_subsistema_percentual AS DOUBLE) AS ear_percentual
FROM read_parquet(
    '{bronze}/ons/reservatorios_diario/*/*.parquet', union_by_name = true, hive_partitioning = false
)
WHERE ear_verif_subsistema_mwmes IS NOT NULL
QUALIFY row_number() OVER (PARTITION BY trim(id_subsistema), CAST(ear_data AS DATE)) = 1
ORDER BY subsistema, data
