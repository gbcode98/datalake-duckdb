-- Micro e minigeração distribuída por município e ano do cadastro na ANEEL.
-- É o ano da última atualização cadastral, que na prática acompanha a conexão.
SELECT
    cod_municipio,
    uf,
    ano_cadastro                            AS ano,
    sum(instalacoes)::BIGINT                AS instalacoes,
    round(sum(potencia_kw) / 1000, 3)       AS mw
FROM geracao_distribuida
WHERE ano_cadastro IS NOT NULL
GROUP BY ALL
ORDER BY cod_municipio, ano
