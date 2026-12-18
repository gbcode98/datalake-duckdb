-- Micro e minigeração distribuída por município (retrato mais recente da ANEEL).
-- O bronze já chega agregado e sem dados pessoais; aqui as fontes viram as mesmas
-- quatro categorias do resto do lake. Biogás e biomassa contam como térmica.
SELECT
    DatGeracaoConjuntoDados::DATE                       AS referencia,
    CodMunicipioIbge::INTEGER                           AS cod_municipio,
    SigUF                                               AS uf,
    CASE DscFonteGeracao
        WHEN 'Radiação solar' THEN 'solar'
        WHEN 'Cinética do vento' THEN 'eolica'
        WHEN 'Potencial hidráulico' THEN 'hidraulica'
        ELSE 'termica'
    END                                                 AS fonte,
    CASE DscPorte WHEN 'Minigeracao' THEN 'mini' ELSE 'micro' END AS porte,
    coalesce(nullif(trim(DscClasseConsumo), ''), 'Não informada') AS classe,
    -- 1900 é o "sem data" do cadastro.
    nullif(AnoAtualizaCadastral, 1900)::INTEGER         AS ano_cadastro,
    sum(QtdEmpreendimentos)::BIGINT                     AS instalacoes,
    round(sum(MdaPotenciaInstaladaKW), 2)               AS potencia_kw,
    sum(QtdUCRecebeCredito)::BIGINT                     AS ucs_recebem_credito
FROM read_parquet('{bronze}/aneel/geracao_distribuida/*/*.parquet', hive_partitioning = true)
WHERE referencia = (
    SELECT max(referencia)
    FROM read_parquet('{bronze}/aneel/geracao_distribuida/*/*.parquet', hive_partitioning = true)
)
GROUP BY ALL
ORDER BY cod_municipio, fonte, porte, classe, ano_cadastro
