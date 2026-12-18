-- Municípios do IBGE com UF, região, contorno, área e um ponto interno (para rótulos).
-- O contorno vem da malha de qualidade mínima. Os poucos polígonos que chegam inválidos
-- (autointerseção) são corrigidos, e da correção ficam só as partes que são polígonos.
WITH nomes AS (
    SELECT *
    FROM read_json('{bronze}/ibge/municipios/*/*.jsonl.gz', hive_partitioning = true)
    QUALIFY ingestao = max(ingestao) OVER ()
),
malha AS (
    SELECT
        codarea::INTEGER                                AS cod_municipio,
        ST_GeomFromGeoJSON(geometry)                    AS bruta
    FROM read_json(
        '{bronze}/ibge/malha_municipios/*/*.jsonl.gz',
        hive_partitioning = true,
        columns = {codarea: 'VARCHAR', geometry: 'JSON'}
    )
    QUALIFY ingestao = max(ingestao) OVER ()
),
corrigida AS (
    SELECT
        cod_municipio,
        CASE WHEN ST_IsValid(bruta) THEN bruta
             ELSE ST_CollectionExtract(ST_MakeValid(bruta), 3) END AS geometria
    FROM malha
)
SELECT
    n."municipio-id"::INTEGER                       AS cod_municipio,
    n."municipio-nome"                              AS municipio,
    n."UF-id"::INTEGER                              AS cod_uf,
    n."UF-sigla"                                    AS uf,
    n."regiao-nome"                                 AS regiao,
    m.geometria,
    round(ST_Area_Spheroid(m.geometria) / 1e6, 1)   AS area_km2,
    ST_Y(ST_PointOnSurface(m.geometria))            AS latitude,
    ST_X(ST_PointOnSurface(m.geometria))            AS longitude
FROM nomes AS n
LEFT JOIN corrigida AS m ON m.cod_municipio = n."municipio-id"::INTEGER
ORDER BY cod_municipio
