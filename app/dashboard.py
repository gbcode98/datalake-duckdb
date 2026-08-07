import streamlit as st
import pandas as pd
import json
import plotly.express as px

st.set_page_config(page_title="Data Lake Demo", layout="wide")
st.title("🏪 Data Lake — Dashboard de Vendas")

# Carrega KPI salvo pelo ETL
with open('app/kpi_data.json') as f:
    dados = pd.DataFrame(json.load(f))

cidades = ['Todas'] + sorted(dados['cidade'].tolist())
selecao = st.sidebar.selectbox("Filtrar por cidade", cidades)

if selecao != 'Todas':
    dados = dados[dados['cidade'] == selecao]

# KPIs
col1, col2, col3 = st.columns(3)
col1.metric("Receita Total", f"R$ {dados['receita_total'].sum():,.2f}")
col2.metric("Unidades Vendidas", f"{dados['total_vendas'].sum():,}")
col3.metric("Ticket Médio", f"R$ {dados['ticket_medio'].mean():,.2f}")

st.divider()

# Gráficos
col_a, col_b = st.columns(2)
col_a.bar_chart(dados.set_index('cidade')['receita_total'])
col_b.bar_chart(dados.set_index('cidade')['total_vendas'])

st.subheader("Dados Detalhados")
st.dataframe(dados, use_container_width=True)
