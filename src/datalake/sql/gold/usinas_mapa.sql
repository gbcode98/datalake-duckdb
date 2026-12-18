-- Usinas a partir de 1 MW com o município onde ficam.
-- 1. Pela coordenada: o ponto cai dentro do contorno do município.
-- 2. Se não há coordenada, ou se ela cai fora de todo contorno (usinas na costa, com o
--    contorno simplificado), pelo primeiro município citado no cadastro da ANEEL.
WITH pelo_ponto AS (
    SELECT u.ceg, m.cod_municipio
    FROM usinas AS u
    JOIN municipios AS m
      ON u.latitude IS NOT NULL
     AND ST_Contains(m.geometria, ST_Point(u.longitude, u.latitude))
    QUALIFY row_number() OVER (PARTITION BY u.ceg ORDER BY m.cod_municipio) = 1
),
citado AS (
    -- "Bento Gonçalves - RS, Cotiporã - RS" -> ("Bento Gonçalves", "RS")
    SELECT
        ceg,
        trim(split_part(split_part(municipios_cadastro, ',', 1), ' - ', 1)) AS nome,
        trim(split_part(split_part(municipios_cadastro, ',', 1), ' - ', 2)) AS uf
    FROM usinas
),
pelo_nome AS (
    SELECT c.ceg, m.cod_municipio
    FROM citado AS c
    JOIN municipios AS m
      ON lower(strip_accents(m.municipio)) = lower(strip_accents(c.nome))
     AND m.uf = c.uf
    QUALIFY row_number() OVER (PARTITION BY c.ceg ORDER BY m.cod_municipio) = 1
)
SELECT
    u.ceg,
    u.nome,
    u.uf,
    u.tipo,
    u.fonte,
    u.combustivel,
    u.fase,
    round(u.potencia_kw / 1000, 2)                  AS potencia_mw,
    u.entrada_operacao,
    m.cod_municipio,
    m.municipio,
    coalesce(u.latitude, m.latitude)                AS latitude,
    coalesce(u.longitude, m.longitude)              AS longitude,
    CASE
        WHEN p.cod_municipio IS NOT NULL THEN 'coordenada'
        WHEN n.cod_municipio IS NOT NULL AND u.latitude IS NOT NULL THEN 'cadastro'
        WHEN n.cod_municipio IS NOT NULL THEN 'centro do município'
    END                                             AS localizacao
FROM usinas AS u
LEFT JOIN pelo_ponto AS p USING (ceg)
LEFT JOIN pelo_nome AS n USING (ceg)
LEFT JOIN municipios AS m ON m.cod_municipio = coalesce(p.cod_municipio, n.cod_municipio)
ORDER BY u.ceg
