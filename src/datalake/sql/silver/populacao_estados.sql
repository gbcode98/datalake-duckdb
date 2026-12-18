-- População residente estimada por estado e ano (SIDRA, tabela 6579).
-- A resposta do SIDRA traz o cabeçalho como primeira linha: o filtro NC = '3' o descarta.
SELECT
    D1C::INTEGER    AS cod_uf,
    D3N::INTEGER    AS ano,
    V::BIGINT       AS populacao
FROM read_json('{bronze}/ibge/populacao_estados/*/*.jsonl.gz', hive_partitioning = true)
WHERE NC = '3'
  AND regexp_full_match(V, '[0-9]+')
QUALIFY row_number() OVER (PARTITION BY D1C, D3N ORDER BY ingestao DESC) = 1
ORDER BY cod_uf, ano
