-- Geração por unidade da federação: soma dos municípios.
SELECT
    g.cod_uf,
    g.uf,
    e.estado,
    e.regiao,
    count(*)                                                    AS municipios,
    sum(g.populacao)::BIGINT                                    AS populacao,
    c.area_km2,
    sum(g.gd_instalacoes)::BIGINT                               AS gd_instalacoes,
    round(sum(g.gd_mw), 3)                                      AS gd_mw,
    round(1e6 * sum(g.gd_mw) / sum(g.populacao), 1)             AS gd_kw_por_mil_hab,
    round(sum(g.gd_mw * g.gd_participacao_solar) / nullif(sum(g.gd_mw), 0), 4)
                                                                AS gd_participacao_solar,
    round(sum(g.gd_mw * g.gd_participacao_residencial) / nullif(sum(g.gd_mw), 0), 4)
                                                                AS gd_participacao_residencial,
    sum(g.usinas_operacao)::BIGINT                              AS usinas_operacao,
    round(sum(g.usinas_mw_operacao), 1)                         AS usinas_mw_operacao,
    round(sum(g.usinas_mw_previstas), 1)                        AS usinas_mw_previstas
FROM geracao_municipio AS g
JOIN estados AS e USING (cod_uf)
LEFT JOIN contornos_uf AS c USING (cod_uf)
GROUP BY g.cod_uf, g.uf, e.estado, e.regiao, c.area_km2
ORDER BY g.cod_uf
