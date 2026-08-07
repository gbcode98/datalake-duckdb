import duckdb

# Local
con = duckdb.connect()
resultado = con.execute("""
    SELECT cidade, receita_total
    FROM 'app/kpi_data.json'
    ORDER BY receita_total DESC
""").df()

print(resultado)
