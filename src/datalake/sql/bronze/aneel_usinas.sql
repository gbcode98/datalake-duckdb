-- Usinas do SIGA (ANEEL) como vieram, mas só a partir de {potencia_minima} kW: o cadastro
-- também lista microusinas de pessoas físicas identificadas pelo nome do titular.
SELECT *
FROM read_csv({arquivo}, delim = ';', header = true, all_varchar = true)
WHERE try_cast(replace(MdaPotenciaOutorgadaKw, ',', '.') AS DOUBLE) >= {potencia_minima}
