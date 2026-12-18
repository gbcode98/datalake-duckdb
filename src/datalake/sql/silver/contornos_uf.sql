-- Contorno e área de cada unidade da federação (malha do IBGE, qualidade mínima).
-- Contorno inválido é corrigido como nos municípios.
WITH malha AS (
    SELECT codarea::INTEGER AS cod_uf, ST_GeomFromGeoJSON(geometry) AS bruta
    FROM read_json(
        '{bronze}/ibge/malha_uf/*/*.jsonl.gz',
        hive_partitioning = true,
        columns = {codarea: 'VARCHAR', geometry: 'JSON'}
    )
    QUALIFY ingestao = max(ingestao) OVER ()
),
corrigida AS (
    SELECT
        cod_uf,
        CASE WHEN ST_IsValid(bruta) THEN bruta
             ELSE ST_CollectionExtract(ST_MakeValid(bruta), 3) END AS geometria
    FROM malha
)
SELECT cod_uf, geometria, round(ST_Area_Spheroid(geometria) / 1e6, 1) AS area_km2
FROM corrigida
ORDER BY cod_uf
