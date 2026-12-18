-- População residente estimada por município (SIDRA, tabela 6579, nível N6).
-- A primeira linha da resposta é o cabeçalho; o filtro NC = '6' a descarta.
SELECT
    D1C::INTEGER    AS cod_municipio,
    D3N::INTEGER    AS ano,
    V::BIGINT       AS populacao
FROM read_json('{bronze}/ibge/populacao_municipios/*/*.jsonl.gz', hive_partitioning = true)
WHERE NC = '6'
  AND regexp_full_match(V, '[0-9]+')
QUALIFY row_number() OVER (PARTITION BY D1C, D3N ORDER BY ingestao DESC) = 1
ORDER BY cod_municipio, ano
