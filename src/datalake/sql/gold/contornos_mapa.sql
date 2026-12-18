-- Contornos em GeoJSON para o mapa do painel, que assim não precisa da extensão espacial.
-- A caixa envolvente de cada área serve para centralizar e aproximar o mapa.
SELECT
    'uf'                            AS nivel,
    c.cod_uf                        AS codigo,
    c.cod_uf,
    e.uf,
    ST_AsGeoJSON(c.geometria)::VARCHAR AS geojson,
    ST_XMin(c.geometria)            AS lon_min,
    ST_XMax(c.geometria)            AS lon_max,
    ST_YMin(c.geometria)            AS lat_min,
    ST_YMax(c.geometria)            AS lat_max
FROM contornos_uf AS c
JOIN estados AS e USING (cod_uf)
UNION ALL
SELECT
    'municipio',
    cod_municipio,
    cod_uf,
    uf,
    ST_AsGeoJSON(geometria)::VARCHAR,
    ST_XMin(geometria),
    ST_XMax(geometria),
    ST_YMin(geometria),
    ST_YMax(geometria)
FROM municipios
WHERE geometria IS NOT NULL
ORDER BY nivel DESC, codigo
