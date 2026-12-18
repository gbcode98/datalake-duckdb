-- Geração distribuída da ANEEL: o arquivo tem uma linha por instalação (4,9 milhões).
-- Entra no lake agregado por município, fonte, porte, classe de consumo e ano do cadastro,
-- com os nomes de coluna da ANEEL. Só as colunas abaixo são lidas: CPF/CNPJ, nome do
-- titular e CEP nunca saem do arquivo temporário.
SELECT
    CodMunicipioIbge,
    SigUF,
    SigTipoGeracao,
    DscFonteGeracao,
    DscPorte,
    DscClasseConsumo,
    year(DthAtualizaCadastralEmpreend)  AS AnoAtualizaCadastral,
    count(*)                            AS QtdEmpreendimentos,
    sum(MdaPotenciaInstaladaKW)         AS MdaPotenciaInstaladaKW,
    sum(QtdUCRecebeCredito)             AS QtdUCRecebeCredito,
    max(DatGeracaoConjuntoDados)        AS DatGeracaoConjuntoDados
FROM read_parquet({arquivo})
GROUP BY ALL
