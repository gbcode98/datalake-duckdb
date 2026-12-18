-- Usinas do SIGA (ANEEL) a partir de 1 MW, no retrato mais recente.
-- Números vêm com vírgula decimal; coordenada 0 significa "sem coordenada".
-- Potência: a fiscalizada para usina em operação, a outorgada para as demais.
WITH siga AS (
    SELECT *
    FROM read_parquet('{bronze}/aneel/usinas/*/*.parquet', hive_partitioning = true)
    QUALIFY referencia = max(referencia) OVER ()
),
tipada AS (
    SELECT
        CodCEG                                                          AS ceg,
        NomEmpreendimento                                               AS nome,
        SigUFPrincipal                                                  AS uf,
        SigTipoGeracao                                                  AS tipo,
        CASE
            WHEN SigTipoGeracao IN ('UHE', 'PCH', 'CGH') THEN 'hidraulica'
            WHEN SigTipoGeracao = 'EOL' THEN 'eolica'
            WHEN SigTipoGeracao = 'UFV' THEN 'solar'
            ELSE 'termica'
        END                                                             AS fonte,
        DscOrigemCombustivel                                            AS origem,
        DscFonteCombustivel                                             AS combustivel,
        CASE DscFaseUsina
            WHEN 'Operação' THEN 'operacao'
            WHEN 'Construção' THEN 'construcao'
            ELSE 'construcao_nao_iniciada'
        END                                                             AS fase,
        try_cast(replace(MdaPotenciaOutorgadaKw, ',', '.') AS DOUBLE)   AS outorgada_kw,
        try_cast(replace(MdaPotenciaFiscalizadaKw, ',', '.') AS DOUBLE) AS fiscalizada_kw,
        nullif(try_cast(replace(NumCoordNEmpreendimento, ',', '.') AS DOUBLE), 0) AS latitude,
        nullif(try_cast(replace(NumCoordEEmpreendimento, ',', '.') AS DOUBLE), 0) AS longitude,
        try_cast(DatEntradaOperacao AS DATE)                            AS entrada_operacao,
        try_cast(DatInicioVigencia AS DATE)                             AS inicio_vigencia,
        DscMuninicpios                                                  AS municipios_cadastro,
        referencia::DATE                                                AS referencia
    FROM siga
)
SELECT
    ceg, nome, uf, tipo, fonte, origem, combustivel, fase, outorgada_kw,
    CASE WHEN fase = 'operacao' AND fiscalizada_kw > 0 THEN fiscalizada_kw ELSE outorgada_kw END
                                                                        AS potencia_kw,
    -- Uma coordenada sem a outra não serve.
    CASE WHEN longitude IS NOT NULL THEN latitude END                   AS latitude,
    CASE WHEN latitude IS NOT NULL THEN longitude END                   AS longitude,
    entrada_operacao, municipios_cadastro, referencia
FROM tipada
-- Algumas usinas aparecem duas vezes (vigências diferentes): fica a mais recente.
QUALIFY row_number() OVER (PARTITION BY ceg ORDER BY inicio_vigencia DESC NULLS LAST) = 1
ORDER BY ceg
