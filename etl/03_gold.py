from minio import Minio
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import io, json, os

client = Minio("localhost:9000", secure=False, access_key="admin", secret_key="password")

# Ler Silver (Parquet)
obj = client.get_object("silver-zone", "vendas/vendas_clean.parquet")
buffer = io.BytesIO(obj.read())
table = pq.read_table(buffer)
df = table.to_pandas()

# Agregações de negócio
gold = df.groupby(['cidade', 'ano_mes']).agg(
    vendas_totais=('quantidade', 'sum'),
    receita_total=('valor_total', 'sum')
).reset_index()

kpi = df.groupby('cidade').agg(
    total_vendas=('quantidade', 'sum'),
    receita_total=('valor_total', 'sum'),
    ticket_medio=('valor_total', lambda x: round(x.sum() / df.loc[x.index, 'quantidade'].sum(), 2))
).reset_index()

# Upload Gold para MinIO
bucket_gold = "gold-zone"
if not client.bucket_exists(bucket_gold):
    client.make_bucket(bucket_gold)

buffer_gold = io.BytesIO()
pq.write_table(pa.Table.from_pandas(gold), buffer_gold, compression='snappy')
buffer_gold.seek(0)
client.put_object(bucket_gold, "vendas/agg_mensal.parquet", buffer_gold, len(buffer_gold.getvalue()))

# Salva KPI local para o dashboard
os.makedirs('app', exist_ok=True)
with open('app/kpi_data.json', 'w') as f:
    json.dump(kpi.to_dict(orient='records'), f)

print("✅ Gold: s3://gold-zone/vendas/agg_mensal.parquet")
print("✅ KPI salvo em app/kpi_data.json")
