-- Relação linear simples entre carga e temperatura máxima em dias úteis:
-- quantos MW médios a carga varia, em média, a cada grau a mais.
SELECT
    subsistema,
    ano,
    count(*)                                        AS dias,
    round(regr_slope(carga_mwmed, temp_max_c), 1)   AS mwmed_por_grau,
    round(corr(carga_mwmed, temp_max_c), 3)         AS correlacao,
    round(avg(carga_mwmed), 1)                      AS carga_media_mwmed,
    round(avg(temp_max_c), 2)                       AS temp_max_media_c
FROM energia_diaria
WHERE NOT fim_de_semana
  AND temp_max_c IS NOT NULL
GROUP BY subsistema, ano
HAVING count(*) >= 30
ORDER BY subsistema, ano
