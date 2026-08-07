from minio import Minio
import os

client = Minio("localhost:9000", secure=False, access_key="admin", secret_key="password")

bucket = "bronze-zone"
if not client.bucket_exists(bucket):
    client.make_bucket(bucket)

arquivo_local = "data/raw/vendas_raw.csv"
client.fput_object(bucket, "vendas/vendas_raw.csv", arquivo_local)
print("✅ Bronze: s3://bronze-zone/vendas/vendas_raw.csv")
