-- Clima diário de cada capital. O Open-Meteo devolve uma lista por variável;
-- unnest() em paralelo transforma as listas em linhas.
-- Cada dia fica com o valor da ingestão mais recente que o trouxe.
WITH series AS (
    SELECT
        _cod_ibge                                   AS cod_ibge,
        ingestao,
        unnest(daily.time)                          AS data,
        unnest(daily.temperature_2m_mean)           AS temp_media_c,
        unnest(daily.temperature_2m_max)            AS temp_max_c,
        unnest(daily.temperature_2m_min)            AS temp_min_c,
        unnest(daily.precipitation_sum)             AS chuva_mm,
        unnest(daily.shortwave_radiation_sum)       AS radiacao_mj_m2,
        unnest(daily.wind_speed_10m_max)            AS vento_max_kmh
    FROM read_json('{bronze}/open_meteo/clima_diario/*/*.jsonl.gz', hive_partitioning = true)
)
SELECT
    cod_ibge::INTEGER       AS cod_ibge,
    data::DATE              AS data,
    temp_media_c::DOUBLE    AS temp_media_c,
    temp_max_c::DOUBLE      AS temp_max_c,
    temp_min_c::DOUBLE      AS temp_min_c,
    chuva_mm::DOUBLE        AS chuva_mm,
    radiacao_mj_m2::DOUBLE  AS radiacao_mj_m2,
    vento_max_kmh::DOUBLE   AS vento_max_kmh
FROM series
WHERE temp_media_c IS NOT NULL
QUALIFY row_number() OVER (PARTITION BY cod_ibge, data ORDER BY ingestao DESC) = 1
ORDER BY cod_ibge, data
