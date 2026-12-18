"""Painel de energia e clima: lê a camada gold do lake com DuckDB."""

from __future__ import annotations

from datetime import timedelta

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from datalake.config import SUBSISTEMAS, Config
from datalake.lake import Lake

# Paleta: slots categóricos validados (claro), tinta e grade do tema.
COR = {
    "azul": "#257de0",
    "laranja": "#f47230",
    "agua": "#00b894",
    "amarelo": "#f2a600",
    "cinza": "#c2c2c2",
    "texto": "#191919",
    "texto2": "#666666",
    "grade": "#e7e7e7",
    "superficie": "#ffffff",
}
FONTES = {  # ordem fixa de empilhamento e de cor
    "hidraulica": ("Hidráulica", COR["azul"]),
    "termica": ("Térmica", COR["laranja"]),
    "eolica": ("Eólica", COR["agua"]),
    "solar": ("Solar", COR["amarelo"]),
}
RECORTES = {"SIN": "Brasil (SIN)", **{k: v for k, v in SUBSISTEMAS.items()}}
PERIODOS = {"12 meses": 365, "2 anos": 730, "Tudo": None}

st.set_page_config(page_title="Energia e clima no Brasil", layout="wide")


# ------------------------------------------------------------------ dados
@st.cache_resource
def _lake() -> Lake:
    return Lake(Config.from_env())


@st.cache_data(ttl=600, show_spinner="Lendo a camada gold...")
def carregar() -> dict[str, pd.DataFrame] | None:
    lake = _lake()
    if not lake.tem_arquivos("gold/energia_diaria"):
        return None
    con = lake.conectar()
    tabelas = {}
    for nome in ("energia_diaria", "matriz_mensal", "sensibilidade_clima"):
        tabelas[nome] = con.sql(f"SELECT * FROM {lake.ler_tabela('gold', nome)}").df()
    if lake.tem_arquivos("qualidade"):
        tabelas["qualidade"] = con.sql(
            f"""SELECT * FROM read_json(
                    '{lake.uri("qualidade")}/*/*/*.jsonl.gz', hive_partitioning = false)
                QUALIFY execucao = max(execucao) OVER (PARTITION BY camada)"""
        ).df()
    return tabelas


def estilo(fig: go.Figure, altura: int) -> go.Figure:
    fig.update_layout(
        height=altura,
        margin=dict(l=8, r=8, t=8, b=8),
        paper_bgcolor=COR["superficie"],
        plot_bgcolor=COR["superficie"],
        font=dict(
            family="system-ui, -apple-system, Segoe UI, sans-serif", size=13, color=COR["texto2"]
        ),
        separators=",.",
        hoverlabel=dict(bgcolor=COR["superficie"], font_color=COR["texto"]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, title=None),
    )
    fig.update_xaxes(showgrid=False, linecolor=COR["cinza"], ticks="", zeroline=False)
    fig.update_yaxes(gridcolor=COR["grade"], gridwidth=1, zeroline=False, linecolor=COR["grade"])
    return fig


def fmt(valor: float, casas: int = 0) -> str:
    texto = f"{valor:,.{casas}f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def sinal(valor: float, casas: int = 1) -> str:
    """Número com sinal no formato brasileiro: +3,5 / -0,2."""
    return ("+" if valor >= 0 else "-") + fmt(abs(valor), casas)


# ------------------------------------------------------------------ página
dados = carregar()
st.title("Energia e clima no Brasil")
if dados is None:
    st.info(
        "O lake ainda não tem a camada gold. Rode a DAG `datalake_energia_clima` no Airflow "
        "(http://localhost:8080) ou `datalake executar` e recarregue a página."
    )
    st.stop()

energia = dados["energia_diaria"]
ultima = energia["data"].max()
st.caption(
    f"Carga, geração e reservatórios do ONS cruzados com o clima das capitais (Open-Meteo), "
    f"ponderado pela população (IBGE). Dados até {ultima:%d/%m/%Y}."
)

filtro_recorte, filtro_periodo = st.columns([2, 3])
recorte = filtro_recorte.selectbox("Subsistema", list(RECORTES), format_func=RECORTES.get, index=0)
periodo = (
    filtro_periodo.segmented_control(
        "Período", list(PERIODOS), default="2 anos", selection_mode="single"
    )
    or "2 anos"
)

serie = energia[energia["subsistema"] == recorte].sort_values("data").copy()
dias = PERIODOS[periodo]
inicio = ultima - timedelta(days=dias) if dias else serie["data"].min()
janela = serie[serie["data"] > inicio]

# ------------------------------------------------------------- indicadores
ult30 = serie[serie["data"] > ultima - timedelta(days=30)]
ano_antes = serie[
    (serie["data"] > ultima - timedelta(days=395)) & (serie["data"] <= ultima - timedelta(days=365))
]


def media(df: pd.DataFrame, coluna: str) -> float | None:
    valor = df[coluna].mean()
    return None if pd.isna(valor) else float(valor)


k1, k2, k3, k4 = st.columns(4)
carga, carga_ant = media(ult30, "carga_mwmed"), media(ano_antes, "carga_mwmed")
k1.metric(
    "Carga média, últimos 30 dias",
    f"{fmt(carga)} MWmed" if carga else "–",
    f"{sinal((carga / carga_ant - 1) * 100)}% vs. um ano antes" if carga and carga_ant else None,
    delta_color="off",
)
ren, ren_ant = (
    media(ult30, "participacao_hidro_eolica_solar"),
    media(ano_antes, "participacao_hidro_eolica_solar"),
)
k2.metric(
    "Hidráulica + eólica + solar, 30 dias",
    f"{ren:.0%}" if ren else "–",
    f"{sinal((ren - ren_ant) * 100)} p.p. vs. um ano antes" if ren and ren_ant else None,
)
ear_atual = serie.dropna(subset=["ear_percentual"]).tail(1)
ear_ant = ano_antes.dropna(subset=["ear_percentual"]).tail(1)
if not ear_atual.empty:
    v = float(ear_atual["ear_percentual"].iloc[0])
    delta = (
        f"{sinal(v - float(ear_ant['ear_percentual'].iloc[0]))} p.p. vs. um ano antes"
        if not ear_ant.empty
        else None
    )
    k3.metric("Reservatórios (energia armazenada)", f"{fmt(v, 1)}%", delta)
temp, temp_ant = media(ult30, "temp_max_c"), media(ano_antes, "temp_max_c")
k4.metric(
    "Temperatura máxima média, 30 dias",
    f"{fmt(temp, 1)} °C" if temp else "–",
    f"{sinal(temp - temp_ant)} °C vs. um ano antes" if temp and temp_ant else None,
    delta_color="off",
)

# ------------------------------------------------------- carga e temperatura
st.subheader("A carga acompanha o calor")
esq, dir_ = st.columns([3, 2], gap="large")

suave = janela.set_index("data")[["carga_mwmed", "temp_max_c"]].rolling("7D").mean().reset_index()
fig = make_subplots(
    rows=2,
    cols=1,
    shared_xaxes=True,
    vertical_spacing=0.12,
    subplot_titles=("Carga (MW médios)", "Temperatura máxima (°C)"),
)
fig.add_trace(
    go.Scatter(
        x=suave["data"],
        y=suave["carga_mwmed"],
        name="Carga",
        line=dict(color=COR["azul"], width=2),
        hovertemplate="%{y:,.0f} MWmed<extra></extra>",
    ),
    row=1,
    col=1,
)
fig.add_trace(
    go.Scatter(
        x=suave["data"],
        y=suave["temp_max_c"],
        name="Temperatura máxima",
        line=dict(color=COR["laranja"], width=2),
        hovertemplate="%{y:.1f} °C<extra></extra>",
    ),
    row=2,
    col=1,
)
estilo(fig, 430).update_layout(showlegend=False, hovermode="x unified", margin=dict(t=28))
fig.update_annotations(font=dict(size=13, color=COR["texto"]), x=0, xanchor="left")
fig.update_xaxes(tickformat="%m/%Y", hoverformat="%d/%m/%Y")
esq.plotly_chart(fig, width="stretch")
esq.caption(
    "Média móvel de 7 dias. Temperatura das capitais, ponderada pela população dos "
    "estados atendidos pelo subsistema."
)

uteis = janela[~janela["fim_de_semana"]].dropna(subset=["temp_max_c"])
ano_atual = int(ultima.year)
destaque = uteis[uteis["ano"] == ano_atual]
fundo = uteis[uteis["ano"] != ano_atual]
fig = go.Figure()
if not fundo.empty:
    fig.add_trace(
        go.Scatter(
            x=fundo["temp_max_c"],
            y=fundo["carga_mwmed"],
            mode="markers",
            name="Anos anteriores",
            marker=dict(
                color=COR["cinza"], size=8, opacity=0.6, line=dict(color=COR["superficie"], width=1)
            ),
            customdata=fundo["data"].dt.strftime("%d/%m/%Y"),
            hovertemplate="%{customdata}<br>%{x:.1f} °C · %{y:,.0f} MWmed<extra></extra>",
        )
    )
fig.add_trace(
    go.Scatter(
        x=destaque["temp_max_c"],
        y=destaque["carga_mwmed"],
        mode="markers",
        name=str(ano_atual),
        marker=dict(color=COR["azul"], size=8, line=dict(color=COR["superficie"], width=1)),
        customdata=destaque["data"].dt.strftime("%d/%m/%Y"),
        hovertemplate="%{customdata}<br>%{x:.1f} °C · %{y:,.0f} MWmed<extra></extra>",
    )
)
if len(destaque) >= 30:
    inclinacao, intercepto = np.polyfit(destaque["temp_max_c"], destaque["carga_mwmed"], 1)
    xs = np.array([destaque["temp_max_c"].min(), destaque["temp_max_c"].max()])
    fig.add_trace(
        go.Scatter(
            x=xs,
            y=inclinacao * xs + intercepto,
            mode="lines",
            showlegend=False,
            hoverinfo="skip",
            line=dict(color=COR["texto2"], width=1.5, dash="dash"),
        )
    )
    fig.add_annotation(
        x=0.01,
        y=0.99,
        xref="paper",
        yref="paper",
        xanchor="left",
        yanchor="top",
        showarrow=False,
        font=dict(color=COR["texto"]),
        text=f"Tendência {ano_atual}: {sinal(inclinacao, 0)} MWmed por °C",
    )
estilo(fig, 430).update_layout(hovermode="closest")
fig.update_xaxes(title_text="Temperatura máxima (°C)", showgrid=True, gridcolor=COR["grade"])
fig.update_yaxes(title_text="Carga (MW médios)")
dir_.plotly_chart(fig, width="stretch")
dir_.caption("Um ponto por dia útil. A linha tracejada é a tendência linear do ano atual.")

# ------------------------------------------------------------ matriz mensal
st.subheader("De onde vem a energia")
matriz = dados["matriz_mensal"]
matriz = matriz[(matriz["subsistema"] == recorte) & (matriz["mes"] > inicio)].copy()
horas_no_mes = matriz["mes"].dt.days_in_month * 24
matriz = matriz[matriz["horas"] >= horas_no_mes]  # só meses fechados
fig = go.Figure()
for fonte, (nome, cor) in FONTES.items():
    parte = matriz[matriz["fonte"] == fonte]
    fig.add_trace(
        go.Bar(
            x=parte["mes"],
            y=parte["geracao_gwh"] / 1000,
            name=nome,
            marker=dict(color=cor, line=dict(color=COR["superficie"], width=1)),
            customdata=parte["participacao"],
            hovertemplate=f"{nome}: " + "%{y:,.2f} TWh (%{customdata:.0%})<extra></extra>",
        )
    )
if not matriz.empty:
    ultimo_mes = matriz["mes"].max()
    fim = matriz[matriz["mes"] == ultimo_mes].set_index("fonte")
    base = 0.0
    for fonte, (nome, _) in FONTES.items():
        if fonte not in fim.index:
            continue
        valor = float(fim.loc[fonte, "geracao_gwh"]) / 1000
        if fim.loc[fonte, "participacao"] >= 0.08:
            fig.add_annotation(
                x=ultimo_mes,
                y=base + valor / 2,
                xanchor="left",
                xshift=14,
                showarrow=False,
                text=f"{nome} {fim.loc[fonte, 'participacao']:.0%}",
                font=dict(color=COR["texto"]),
            )
        base += valor
estilo(fig, 400).update_layout(
    barmode="stack",
    bargap=0.25,
    hovermode="x unified",
    margin=dict(r=120),
    legend=dict(traceorder="normal"),
)
fig.update_xaxes(tickformat="%m/%Y", hoverformat="%m/%Y")
if not matriz.empty:
    meio_mes = timedelta(days=16)
    fig.update_xaxes(range=[matriz["mes"].min() - meio_mes, matriz["mes"].max() + meio_mes])
fig.update_yaxes(title_text="TWh por mês")
st.plotly_chart(fig, width="stretch")
st.caption(
    "Meses completos. A térmica inclui gás, carvão, óleo, nuclear e biomassa. "
    "Rótulos à direita: participação no último mês."
)

# ------------------------------------------------ reservatórios e sensibilidade
esq, dir_ = st.columns([3, 2], gap="large")
esq.subheader("Reservatórios")
reserv = janela.dropna(subset=["ear_percentual"])
fig = go.Figure(
    go.Scatter(
        x=reserv["data"],
        y=reserv["ear_percentual"],
        line=dict(color=COR["azul"], width=2),
        fill="tozeroy",
        fillcolor="rgba(37,125,224,0.10)",
        name="EAR",
        hovertemplate="%{x|%d/%m/%Y}: %{y:.1f}%<extra></extra>",
    )
)
estilo(fig, 320).update_layout(showlegend=False)
fig.update_xaxes(tickformat="%m/%Y")
fig.update_yaxes(title_text="% da capacidade", range=[0, 100])
esq.plotly_chart(fig, width="stretch")
esq.caption("Energia armazenada nos reservatórios, em % da capacidade máxima.")

dir_.subheader("Sensibilidade ao calor")
sens = dados["sensibilidade_clima"]
sens = sens[sens["subsistema"] == recorte].sort_values("ano", ascending=False)
dir_.dataframe(
    pd.DataFrame(
        {
            "Ano": sens["ano"].astype(str),
            "MWmed por °C": sens["mwmed_por_grau"].map(lambda v: sinal(v, 0)),
            "Correlação": sens["correlacao"].map(lambda v: fmt(v, 2)),
            "Dias úteis": sens["dias"].astype(str),
        }
    ),
    hide_index=True,
    width="stretch",
)
dir_.caption(
    "Quanto a carga varia, em média, a cada grau a mais de temperatura máxima "
    "(regressão linear simples em dias úteis)."
)

# ----------------------------------------------------------- tabela e fontes
with st.expander("Ver os dados do período em tabela"):
    colunas = [
        "data",
        "carga_mwmed",
        "hidraulica_mwmed",
        "termica_mwmed",
        "eolica_mwmed",
        "solar_mwmed",
        "ear_percentual",
        "temp_max_c",
        "chuva_mm",
    ]
    tabela = janela[colunas].sort_values("data", ascending=False)
    st.dataframe(
        tabela,
        hide_index=True,
        width="stretch",
        column_config={"data": st.column_config.DateColumn("Data", format="DD/MM/YYYY")},
    )
    st.download_button(
        "Baixar CSV",
        tabela.to_csv(index=False).encode("utf-8"),
        file_name=f"energia_diaria_{recorte}.csv",
        mime="text/csv",
    )

qualidade = dados.get("qualidade")
if qualidade is not None and not qualidade.empty:
    ok = int(qualidade["ok"].sum())
    total = len(qualidade)
    quando = pd.to_datetime(qualidade["execucao"].max(), format="%Y%m%dT%H%M%S")
    st.caption(
        f"Qualidade: {ok} de {total} checagens sem problema na última execução "
        f"({quando:%d/%m/%Y %H:%M} UTC)."
    )
st.caption(
    "Fontes: [ONS, dados abertos](https://dados.ons.org.br) (CC-BY) · "
    "[IBGE](https://servicodados.ibge.gov.br/api/docs) · "
    "[Open-Meteo](https://open-meteo.com) (CC-BY 4.0, reanálise ERA5)."
)
