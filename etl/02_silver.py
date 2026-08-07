from minio import Minio
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import io

client = Minio("localhost:9000", secure=False, access_key="admin", secret_key="password")

# 1. Ler dados crus do MinIO
obj = client.get_object("bronze-zone", "vendas/vendas_raw.csv")
df = pd.read_csv(obj)
df['data'] = pd.to_datetime(df['data'])

# 2. Limpeza e enriquecimento
df = df.dropna().drop_duplicates()
df['valor_total'] = df['quantidade'] * df['valor_unitario']
df['ano_mes'] = df['data'].dt.to_period('M').astype(str)

# 3. Converter para Parquet e enviar ao Silver (particionado por categoria/loja se desejar)
bucket = "silver-zone"
if not client.bucket_exists(bucket):
    client.make_bucket(bucket)

buffer = io.BytesIO()
pq.write_table(pa.Table.from_pandas(df), buffer, compression='snappy')
buffer.seek(0)

client.put_object(
    bucket, "vendas/vendas_clean.parquet",
    buffer, len(buffer.getvalue()),
    content_type='application/octet-stream'
)
print("✅ Silver: s3://silver-zone/vendas/vendas_clean.parquet")
