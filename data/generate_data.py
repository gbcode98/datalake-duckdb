import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import os

np.random.seed(42)
cidades = ['São Paulo', 'Rio de Janeiro', 'Belo Horizonte', 'Curitiba', 'Salvador']
produtos = ['Arroz', 'Feijão', 'Macarrão', 'Açúcar', 'Café', 'Óleo', 'Sabonete', 'Papel']
categorias = ['Alimentos'] * 5 + ['Limpeza'] * 3

datas = [datetime(2023, 1, 1) + timedelta(days=np.random.randint(0, 180)) for _ in range(1000)]

df = pd.DataFrame({
    'data': datas,
    'produto': np.random.choice(produtos, 1000),
    'categoria': np.random.choice(categorias, 1000),
    'quantidade': np.random.randint(1, 20, 1000),
    'valor_unitario': np.round(np.random.uniform(3.0, 50.0, 1000), 2),
    'cidade': np.random.choice(cidades, 1000)
})

os.makedirs('data/raw', exist_ok=True)
df.to_csv('data/raw/vendas_raw.csv', index=False)
print("✓ Dados gerados em data/raw/vendas_raw.csv")
