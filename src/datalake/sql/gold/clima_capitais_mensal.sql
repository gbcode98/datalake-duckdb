-- Clima mensal de cada capital, com o subsistema e a população do estado,
-- que é o peso da capital na média de clima do subsistema.
SELECT
    e.cod_ibge_capital                      AS cod_ibge,
    e.capital,
    e.uf,
    e.estado,
    e.subsistema,
    e.latitude,
    e.longitude,
    date_trunc('month', c.data)::DATE       AS mes,
    count(*)                                AS dias,
    round(avg(c.temp_media_c), 2)           AS temp_media_c,
    round(avg(c.temp_max_c), 2)             AS temp_max_c,
    round(sum(c.chuva_mm), 1)               AS chuva_mm,
    any_value(p.populacao)                  AS populacao
FROM clima_diario AS c
JOIN estados AS e ON e.cod_ibge_capital = c.cod_ibge
ASOF LEFT JOIN populacao_estados AS p ON p.cod_uf = e.cod_uf AND year(c.data) >= p.ano
GROUP BY ALL
ORDER BY cod_ibge, mes
