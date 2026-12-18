-- Estados com região, capital, centroide da capital e subsistema do ONS.
-- Fontes: IBGE (localidades e malhas) + tabela de referência `referencia_capitais`.
WITH estados AS (
    SELECT *
    FROM read_json('{bronze}/ibge/estados/*/*.jsonl.gz', hive_partitioning = true)
    QUALIFY ingestao = max(ingestao) OVER ()
),
capitais AS (
    SELECT *
    FROM read_json('{bronze}/ibge/capitais/*/*.jsonl.gz', hive_partitioning = true)
    QUALIFY ingestao = max(ingestao) OVER ()
),
centroides AS (
    SELECT *
    FROM read_json('{bronze}/ibge/capitais_malhas/*/*.jsonl.gz', hive_partitioning = true)
    QUALIFY ingestao = max(ingestao) OVER ()
)
SELECT
    e.id::INTEGER                       AS cod_uf,
    e.sigla                             AS uf,
    e.nome                              AS estado,
    e.regiao.nome                       AS regiao,
    r.subsistema,
    r.cod_ibge_capital,
    c.nome                              AS capital,
    m.centroide.latitude::DOUBLE        AS latitude,
    m.centroide.longitude::DOUBLE       AS longitude
FROM estados AS e
JOIN referencia_capitais AS r ON r.uf = e.sigla
LEFT JOIN capitais AS c ON c.id::INTEGER = r.cod_ibge_capital
LEFT JOIN centroides AS m ON m.id::INTEGER = r.cod_ibge_capital
ORDER BY cod_uf
