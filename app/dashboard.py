"""Painel de energia e clima: lê a camada gold do lake com DuckDB."""

from __future__ import annotations

from datetime import timedelta
from html import escape

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots
from tema import CLARO, ESCURO, css, estilo

from datalake.config import SUBSISTEMAS, Config
from datalake.lake import Lake

FONTES = {  # ordem fixa de empilhamento e de cor
    "hidraulica": "Hidráulica",
    "termica": "Térmica",
    "eolica": "Eólica",
    "solar": "Solar",
}
RECORTES = {"SIN": "Brasil (SIN)", **SUBSISTEMAS}
PERIODOS = {"12 meses": 365, "2 anos": 730, "Tudo": None}
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
TICKS_MES = pd.date_range("2000-01-01", periods=12, freq="MS")
TEMAS = {"escuro": ":material/dark_mode: Escuro", "claro": ":material/light_mode: Claro"}
SEM_BARRA = {"displayModeBar": False}

st.set_page_config(
    page_title="Energia e clima no Brasil", page_icon=":material/bolt:", layout="wide"
)


# ------------------------------------------------------------------- tema
def _ao_trocar_tema() -> None:
    escolha = st.session_state.get("tema")
    if escolha is None:  # clicar no tema já marcado desmarca: mantém o anterior
        escolha = st.session_state.get("tema_anterior", "escuro")
        st.session_state["tema"] = escolha
    st.session_state["tema_anterior"] = escolha
    st.query_params["tema"] = escolha


if "tema" not in st.session_state:
    st.session_state["tema"] = "claro" if st.query_params.get("tema") == "claro" else "escuro"
T = CLARO if st.session_state["tema"] == "claro" else ESCURO
st.html(css(T))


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
    for nome in ("energia_diaria", "matriz_mensal", "sensibilidade_clima", "clima_capitais_mensal"):
        if lake.tem_arquivos(f"gold/{nome}"):
            tabelas[nome] = con.sql(f"SELECT * FROM {lake.ler_tabela('gold', nome)}").df()
    if lake.tem_arquivos("qualidade"):
        tabelas["qualidade"] = con.sql(
            f"""SELECT * FROM read_json(
                    '{lake.uri("qualidade")}/*/*/*.jsonl.gz', hive_partitioning = false)
                QUALIFY execucao = max(execucao) OVER (PARTITION BY camada)"""
        ).df()
    return tabelas


# --------------------------------------------------------------- formatos
def fmt(valor: float, casas: int = 0) -> str:
    texto = f"{valor:,.{casas}f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def sinal(valor: float, casas: int = 1) -> str:
    """Número com sinal no formato brasileiro: +3,5 / -0,2."""
    return ("+" if valor >= 0 else "−") + fmt(abs(valor), casas)


def mes_ano(data: pd.Timestamp) -> str:
    return f"{MESES[data.month - 1]}/{data.year}"


def media(df: pd.DataFrame, coluna: str) -> float | None:
    valor = df[coluna].mean()
    return None if pd.isna(valor) else float(valor)


# ------------------------------------------------------- blocos de página
def html(conteudo: str) -> None:
    st.html(conteudo)


def cabecalho(titulo: str, subtitulo: str = "") -> None:
    sub = f"<p>{subtitulo}</p>" if subtitulo else ""
    html(f'<div class="cab"><h3>{titulo}</h3>{sub}</div>')


def nota(texto: str) -> None:
    html(f'<p class="nota">{texto}</p>')


def destaque(texto: str) -> None:
    html(f'<div class="destaque">{texto}</div>')


def mostrar(fig: go.Figure) -> None:
    st.plotly_chart(fig, width="stretch", theme=None, config=SEM_BARRA)


def cartao(chave: str):
    return st.container(border=True, key=f"cartao_{chave}")


def variacao(valor: float, unidade: str, casas: int = 1, melhor_se_sobe: bool | None = None) -> str:
    """Delta do indicador. Só leva cor (com seta) quando subir é claramente bom ou ruim."""
    if melhor_se_sobe is None:
        return f'<div class="delta"><b>{sinal(valor, casas)}{unidade}</b> vs. um ano antes</div>'
    bom = (valor >= 0) == melhor_se_sobe
    seta = "▲" if valor >= 0 else "▼"
    return (
        f'<div class="delta {"bom" if bom else "ruim"}"><b>{seta} {sinal(valor, casas)}{unidade}'
        "</b> vs. um ano antes</div>"
    )


def mini_grafico(valores: pd.Series, cor: str) -> str:
    v = valores.dropna().to_numpy(dtype=float)
    if len(v) < 2:
        return ""
    baixo, alto = v.min(), v.max()
    amplitude = (alto - baixo) or 1.0
    xs = np.linspace(0, 100, len(v))
    ys = 38 - (v - baixo) / amplitude * 34
    pontos = " ".join(f"{x:.2f},{y:.2f}" for x, y in zip(xs, ys, strict=True))
    return (
        '<svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true">'
        f'<polygon points="0,40 {pontos} 100,40" fill="{cor}" fill-opacity="0.13"/>'
        f'<polyline points="{pontos}" fill="none" stroke="{cor}" stroke-width="2" '
        'vector-effect="non-scaling-stroke" stroke-linejoin="round" stroke-linecap="round"/>'
        "</svg>"
    )


def indicador(rotulo: str, valor: str, unidade: str, delta: str, cor: str, serie: pd.Series) -> str:
    return (
        f'<div class="kpi" style="--cor:{cor}"><div class="rotulo">{rotulo}</div>'
        f'<div class="valor">{valor}<small>{unidade}</small></div>{delta}'
        f'{mini_grafico(serie, cor)}<div class="rodape">últimos 90 dias</div></div>'
    )


def por_dia_do_ano(serie: pd.DataFrame, coluna: str, escala: float, suavizar: bool) -> pd.DataFrame:
    s = serie.set_index("data")[coluna].dropna()
    if suavizar:
        s = s.rolling("7D").mean()
    df = s.rename("v").reset_index()
    df = df[df["data"].dt.strftime("%m-%d") != "02-29"]  # 29/2 só existe em ano bissexto
    df["v"] = df["v"] / escala
    df["ano"] = df["data"].dt.year
    df["x"] = pd.to_datetime("2000-" + df["data"].dt.strftime("%m-%d"))
    return df


def figura_ano_a_ano(df: pd.DataFrame, cor: str, hover: str, altura: int) -> go.Figure:
    """Ano atual contra a faixa (mín.–máx.) dos anteriores e o ano passado em destaque."""
    atual = int(df["ano"].max())
    anteriores = df[df["ano"] < atual]
    fig = go.Figure()
    if anteriores["ano"].nunique() >= 2:
        faixa = anteriores.groupby("x")["v"].agg(["min", "max"]).reset_index()
        rotulo = f"Faixa {anteriores['ano'].min()}–{anteriores['ano'].max()}"
        fig.add_trace(
            go.Scatter(
                x=faixa["x"], y=faixa["max"], line=dict(width=0), hoverinfo="skip", showlegend=False
            )
        )
        fig.add_trace(
            go.Scatter(
                x=faixa["x"],
                y=faixa["min"],
                line=dict(width=0),
                fill="tonexty",
                fillcolor=T.faixa,
                name=rotulo,
                hoverinfo="skip",
            )
        )
    for ano, cor_linha, largura in ((atual - 1, T.anteriores, 1.6), (atual, cor, 2.6)):
        parte = df[df["ano"] == ano]
        if not parte.empty:
            fig.add_trace(
                go.Scatter(
                    x=parte["x"],
                    y=parte["v"],
                    name=str(ano),
                    hovertemplate=hover,
                    line=dict(color=cor_linha, width=largura),
                )
            )
    estilo(fig, T, altura).update_layout(hovermode="x unified")
    fig.update_xaxes(
        tickvals=TICKS_MES, ticktext=MESES, hoverformat="%d/%m", range=["2000-01-01", "2000-12-31"]
    )
    return fig


# ------------------------------------------------------------------ página
dados = carregar()
topo, seletor_tema = st.columns([5, 1.25], vertical_alignment="top")
seletor_tema.segmented_control(
    "Tema",
    list(TEMAS),
    format_func=TEMAS.get,
    key="tema",
    on_change=_ao_trocar_tema,
    label_visibility="collapsed",
)

if dados is None:
    topo.html(
        '<div class="topo"><div class="kicker">Data lake · energia e clima</div>'
        '<div class="titulo">Energia e clima no Brasil</div></div>'
    )
    st.info(
        "O lake ainda não tem a camada gold. Rode a DAG `datalake_energia_clima` no Airflow "
        "(http://localhost:8080) ou `datalake executar` e recarregue a página."
    )
    st.stop()

energia = dados["energia_diaria"]
ultima = energia["data"].max()
qualidade = dados.get("qualidade")
selos = [f"Dados até {ultima:%d/%m/%Y}", "ONS · IBGE · Open-Meteo"]
if qualidade is not None and not qualidade.empty:
    ok, total = int(qualidade["ok"].sum()), len(qualidade)
    classe = "selo ok" if ok == total else "selo"
    selos.insert(1, f'<span class="{classe}">{ok} de {total} checagens ok</span>')
selos_html = "".join(
    selo if selo.startswith("<span") else f'<span class="selo">{selo}</span>' for selo in selos
)
topo.html(
    '<div class="topo"><div class="kicker">Data lake · energia e clima</div>'
    '<div class="titulo">Energia e clima no Brasil</div>'
    '<p class="sub">Carga, geração e reservatórios do ONS cruzados com o clima das 27 capitais '
    "(Open-Meteo), ponderado pela população dos estados (IBGE).</p>"
    f'<div class="selos">{selos_html}</div></div>'
)

filtro_recorte, filtro_periodo, _ = st.columns([1.4, 1.6, 4])
recorte = filtro_recorte.selectbox("Subsistema", list(RECORTES), format_func=RECORTES.get)
periodo = (
    filtro_periodo.segmented_control("Período", list(PERIODOS), default="2 anos", key="periodo")
    or "2 anos"
)

serie = energia[energia["subsistema"] == recorte].sort_values("data").copy()
dias = PERIODOS[periodo]
inicio = ultima - timedelta(days=dias) if dias else serie["data"].min() - timedelta(days=1)
janela = serie[serie["data"] > inicio]
nome_recorte = RECORTES[recorte]

# ------------------------------------------------------------- indicadores
ult30 = serie[serie["data"] > ultima - timedelta(days=30)]
ano_antes = serie[
    (serie["data"] > ultima - timedelta(days=395)) & (serie["data"] <= ultima - timedelta(days=365))
]
ult90 = serie[serie["data"] > ultima - timedelta(days=90)].set_index("data")
suave90 = ult90[["carga_mwmed", "participacao_hidro_eolica_solar", "temp_max_c"]].rolling("7D")
suave90 = suave90.mean()

cartoes = []
carga, carga_ant = media(ult30, "carga_mwmed"), media(ano_antes, "carga_mwmed")
if carga:
    delta = variacao((carga / carga_ant - 1) * 100, "%") if carga_ant else ""
    cartoes.append(
        indicador(
            "Carga média · 30 dias",
            fmt(carga / 1000, 1),
            "GW médios",
            delta,
            T.carga,
            suave90["carga_mwmed"],
        )
    )
ren, ren_ant = (
    media(ult30, "participacao_hidro_eolica_solar"),
    media(ano_antes, "participacao_hidro_eolica_solar"),
)
if ren:
    delta = variacao((ren - ren_ant) * 100, " p.p.", melhor_se_sobe=True) if ren_ant else ""
    cartoes.append(
        indicador(
            "Hidráulica + eólica + solar",
            fmt(ren * 100, 0),
            "% da geração",
            delta,
            T.renovavel,
            suave90["participacao_hidro_eolica_solar"],
        )
    )
com_ear = serie.dropna(subset=["ear_percentual"])
if not com_ear.empty:
    data_ear = com_ear["data"].iloc[-1]
    ear = float(com_ear["ear_percentual"].iloc[-1])
    ear_ant = com_ear.set_index("data")["ear_percentual"].asof(data_ear - timedelta(days=365))
    delta = variacao(ear - ear_ant, " p.p.", melhor_se_sobe=True) if pd.notna(ear_ant) else ""
    cartoes.append(
        indicador(
            f"Reservatórios · {data_ear:%d/%m}",
            fmt(ear, 1),
            "% da capacidade",
            delta,
            T.reservatorio,
            ult90["ear_percentual"],
        )
    )
temp, temp_ant = media(ult30, "temp_max_c"), media(ano_antes, "temp_max_c")
if temp:
    delta = variacao(temp - temp_ant, " °C") if temp_ant else ""
    cartoes.append(
        indicador(
            "Temperatura máxima · 30 dias",
            fmt(temp, 1),
            "°C",
            delta,
            T.temperatura,
            suave90["temp_max_c"],
        )
    )
html(f'<div class="kpis">{"".join(cartoes)}</div>')

aba_carga, aba_geracao, aba_reserv, aba_mapa, aba_dados = st.tabs(
    [
        ":material/bolt: Carga e clima",
        ":material/solar_power: Geração",
        ":material/water_drop: Reservatórios",
        ":material/map: Mapa das capitais",
        ":material/table_rows: Dados",
    ]
)

# ---------------------------------------------------------- carga e clima
with aba_carga:
    esq, dir_ = st.columns([3, 2], gap="medium")
    with esq, cartao("serie"):
        cabecalho("A carga acompanha o calor", f"{nome_recorte} · média móvel de 7 dias")
        suave = (
            janela.set_index("data")[["carga_mwmed", "temp_max_c"]].rolling("7D").mean()
        ).reset_index()
        fig = make_subplots(
            rows=2,
            cols=1,
            shared_xaxes=True,
            vertical_spacing=0.13,
            subplot_titles=("Carga (GW médios)", "Temperatura máxima (°C)"),
        )
        fig.add_trace(
            go.Scatter(
                x=suave["data"],
                y=suave["carga_mwmed"] / 1000,
                name="Carga",
                line=dict(color=T.carga, width=2),
                hovertemplate="%{y:.1f} GW",
            ),
            row=1,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=suave["data"],
                y=suave["temp_max_c"],
                name="Temperatura máxima",
                line=dict(color=T.temperatura, width=2),
                hovertemplate="%{y:.1f} °C",
            ),
            row=2,
            col=1,
        )
        estilo(fig, T, 392, legenda=False).update_layout(hovermode="x unified", margin=dict(t=24))
        fig.update_annotations(font=dict(size=12.5, color=T.texto), x=0, xanchor="left")
        fig.update_xaxes(tickformat="%m/%Y", hoverformat="%d/%m/%Y")
        mostrar(fig)
        nota(
            "Temperatura das capitais ponderada pela população dos estados atendidos "
            "pelo subsistema."
        )

    with dir_, cartao("dispersao"):
        ano_atual = int(ultima.year)
        cabecalho("Cada ponto é um dia útil", f"Temperatura × carga · {ano_atual} em destaque")
        uteis = janela[~janela["fim_de_semana"]].dropna(subset=["temp_max_c"])
        atual = uteis[uteis["ano"] == ano_atual]
        fundo = uteis[uteis["ano"] != ano_atual]
        fig = go.Figure()
        for parte, nome, cor in (
            (fundo, "Anos anteriores", T.anteriores),
            (atual, str(ano_atual), T.carga),
        ):
            if parte.empty:
                continue
            fig.add_trace(
                go.Scatter(
                    x=parte["temp_max_c"],
                    y=parte["carga_mwmed"] / 1000,
                    mode="markers",
                    name=nome,
                    customdata=parte["data"].dt.strftime("%d/%m/%Y"),
                    marker=dict(
                        color=cor,
                        size=8,
                        opacity=0.85 if nome != str(ano_atual) else 1,
                        line=dict(color=T.cartao, width=1),
                    ),
                    hovertemplate="%{customdata}<br>%{x:.1f} °C · %{y:.1f} GW<extra></extra>",
                )
            )
        if len(atual) >= 30:
            inclinacao, intercepto = np.polyfit(atual["temp_max_c"], atual["carga_mwmed"], 1)
            xs = np.array([atual["temp_max_c"].min(), atual["temp_max_c"].max()])
            fig.add_trace(
                go.Scatter(
                    x=xs,
                    y=(inclinacao * xs + intercepto) / 1000,
                    mode="lines",
                    showlegend=False,
                    hoverinfo="skip",
                    line=dict(color=T.texto2, width=1.5, dash="dash"),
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
                text=f"{sinal(inclinacao, 0)} MWmed por °C em {ano_atual}",
            )
        estilo(fig, T, 392).update_layout(hovermode="closest")
        fig.update_xaxes(title_text="Temperatura máxima (°C)", showgrid=True, gridcolor=T.grade)
        fig.update_yaxes(title_text="Carga (GW médios)")
        mostrar(fig)
        nota("A linha tracejada é a tendência linear do ano atual.")

    esq, dir_ = st.columns([3, 2], gap="medium")
    with esq, cartao("carga_anual"):
        cabecalho("Comparação ano a ano", f"Carga de {nome_recorte} · média móvel de 7 dias")
        anual = por_dia_do_ano(serie, "carga_mwmed", 1000, suavizar=True)
        mostrar(figura_ano_a_ano(anual, T.carga, "%{y:.1f} GW", 330))
        datas_30 = set(ult30["data"].dt.strftime("%m-%d"))
        mesmas_datas = serie["data"].dt.strftime("%m-%d").isin(datas_30)
        base = serie[(serie["ano"] < ultima.year) & mesmas_datas]
        if carga and not base.empty:
            dif = (carga / base["carga_mwmed"].mean() - 1) * 100
            lado = "acima" if dif >= 0 else "abaixo"
            destaque(
                f"Nos últimos 30 dias, a carga de {nome_recorte} ficou "
                f"<b>{fmt(abs(dif), 1)}% {lado}</b> da média das mesmas datas em "
                f"{int(base['ano'].min())}–{int(base['ano'].max())}."
            )

    with dir_, cartao("sensibilidade"):
        cabecalho("Sensibilidade ao calor", "MW médios a mais na carga por °C de máxima")
        sens = dados["sensibilidade_clima"]
        sens = sens[sens["subsistema"] == recorte].sort_values("ano", ascending=False)
        if not sens.empty:
            maior = float(sens["mwmed_por_grau"].abs().max()) or 1.0
            linhas = "".join(
                f"<tr><td>{int(r.ano)}</td><td><span class='barra' "
                f"style='width:{abs(r.mwmed_por_grau) / maior * 90:.0f}px'></span>"
                f"{sinal(r.mwmed_por_grau, 0)}</td><td>{fmt(r.correlacao, 2)}</td>"
                f"<td>{int(r.dias)}</td></tr>"
                for r in sens.itertuples()
            )
            html(
                '<div class="tabela"><table><thead><tr><th>Ano</th><th>MWmed por °C</th>'
                f"<th>Correlação</th><th>Dias úteis</th></tr></thead><tbody>{linhas}</tbody>"
                "</table></div>"
            )
            ultimo = sens.iloc[0]
            destaque(
                f"Em {int(ultimo.ano)}, cada grau a mais na máxima somou "
                f"<b>{fmt(ultimo.mwmed_por_grau, 0)} MWmed</b> à carga em dias úteis "
                f"(correlação {fmt(ultimo.correlacao, 2)})."
            )
        nota("Regressão linear simples em dias úteis de cada ano.")

# ---------------------------------------------------------------- geração
with aba_geracao:
    matriz_toda = dados["matriz_mensal"]
    matriz_toda = matriz_toda[matriz_toda["subsistema"] == recorte].copy()
    horas_no_mes = matriz_toda["mes"].dt.days_in_month * 24
    matriz_toda = matriz_toda[matriz_toda["horas"] >= horas_no_mes]  # só meses fechados
    matriz = matriz_toda[matriz_toda["mes"] > inicio]

    esq, dir_ = st.columns([3, 2], gap="medium")
    with esq, cartao("matriz"):
        cabecalho("De onde vem a energia", f"{nome_recorte} · TWh por mês, meses completos")
        fig = go.Figure()
        for fonte, nome in FONTES.items():
            parte = matriz[matriz["fonte"] == fonte]
            fig.add_trace(
                go.Bar(
                    x=parte["mes"],
                    y=parte["geracao_gwh"] / 1000,
                    name=nome,
                    marker=dict(color=T.fontes[fonte], line=dict(color=T.cartao, width=1)),
                    customdata=parte["participacao"],
                    hovertemplate="%{y:.2f} TWh (%{customdata:.0%})",
                )
            )
        if not matriz.empty:
            ultimo_mes = matriz["mes"].max()
            fim = matriz[matriz["mes"] == ultimo_mes].set_index("fonte")
            base_y = 0.0
            for fonte, nome in FONTES.items():
                if fonte not in fim.index:
                    continue
                valor = float(fim.loc[fonte, "geracao_gwh"]) / 1000
                if fim.loc[fonte, "participacao"] >= 0.08:
                    fig.add_annotation(
                        x=ultimo_mes,
                        y=base_y + valor / 2,
                        xanchor="left",
                        xshift=14,
                        showarrow=False,
                        text=f"{nome} {fim.loc[fonte, 'participacao']:.0%}",
                    )
                base_y += valor
        estilo(fig, T, 400).update_layout(
            barmode="stack",
            bargap=0.22,
            hovermode="x unified",
            margin=dict(r=118),
            legend=dict(traceorder="normal"),
        )
        fig.update_xaxes(tickformat="%m/%Y", hoverformat="%m/%Y")
        if not matriz.empty:
            meio = timedelta(days=16)
            fig.update_xaxes(range=[matriz["mes"].min() - meio, matriz["mes"].max() + meio])
        mostrar(fig)
        nota(
            "A térmica inclui gás, carvão, óleo, nuclear e biomassa. Rótulos à direita: "
            "participação no último mês."
        )

    with dir_, cartao("participacao"):
        cabecalho("Participação por fonte", "Último mês completo contra o mesmo mês um ano antes")
        if not matriz_toda.empty:
            ultimo_mes = matriz_toda["mes"].max()
            comparar = [ultimo_mes, ultimo_mes - pd.DateOffset(years=1)]
            blocos = []
            partes_por_mes = {}
            for mes in comparar:
                linha = matriz_toda[matriz_toda["mes"] == mes].set_index("fonte")["participacao"]
                if linha.empty:
                    continue
                partes_por_mes[mes] = linha
                segmentos = "".join(
                    f'<div style="flex:{linha.get(f, 0):.4f};background:{T.fontes[f]}" '
                    f'title="{n} {linha.get(f, 0):.0%}"></div>'
                    for f, n in FONTES.items()
                    if linha.get(f, 0) > 0
                )
                legenda = "".join(
                    f'<span style="--cor:{T.fontes[f]}">{n} <b>{fmt(linha.get(f, 0) * 100, 0)}%'
                    "</b></span>"
                    for f, n in FONTES.items()
                )
                blocos.append(
                    f'<div class="segbar-rot">{mes_ano(mes)}</div>'
                    f'<div class="segbar">{segmentos}</div><div class="legenda">{legenda}</div>'
                )
            html("".join(blocos))
            if len(partes_por_mes) == 2:
                agora, antes = (partes_por_mes[m] for m in comparar)
                solar, solar_ant = agora.get("solar", 0), antes.get("solar", 0)
                eolica = agora.get("eolica", 0)
                destaque(
                    f"Em {mes_ano(ultimo_mes)}, a solar gerou <b>{fmt(solar * 100, 1)}%</b> "
                    f"da energia de {nome_recorte}, contra {fmt(solar_ant * 100, 1)}% um ano "
                    f"antes. Somada à eólica, são {fmt((solar + eolica) * 100, 0)}%."
                )

# ---------------------------------------------------------- reservatórios
with aba_reserv:
    esq, dir_ = st.columns([3, 2], gap="medium")
    with esq, cartao("ear_anual"):
        cabecalho(
            "Comparação ano a ano", f"Energia armazenada em {nome_recorte}, % da capacidade máxima"
        )
        anual = por_dia_do_ano(serie, "ear_percentual", 1, suavizar=False)
        if anual.empty:
            st.info("Sem dados de reservatórios para este recorte.")
        else:
            fig = figura_ano_a_ano(anual, T.reservatorio, "%{y:.1f}%", 400)
            fig.update_yaxes(range=[0, 100], ticksuffix="%")
            mostrar(fig)
        nota(
            "Dado diário do ONS, sem suavização. O Norte enche e esvazia mais rápido que os "
            "outros subsistemas."
        )

    with dir_, cartao("medidores"):
        cabecalho("Como estão os reservatórios", "Último dado e variação em um ano")
        itens = []
        for codigo in RECORTES:
            sub = energia[energia["subsistema"] == codigo].dropna(subset=["ear_percentual"])
            if sub.empty:
                continue
            sub = sub.sort_values("data").set_index("data")["ear_percentual"]
            valor = float(sub.iloc[-1])
            antes = sub.asof(sub.index[-1] - timedelta(days=365))
            texto_delta = ""
            if pd.notna(antes):
                d = valor - antes
                classe = "bom" if d >= 0 else "ruim"
                seta = "▲" if d >= 0 else "▼"
                texto_delta = (
                    f'<div class="delta {classe}"><b>{seta} {sinal(d, 1)} p.p.</b> '
                    "vs. um ano antes</div>"
                )
            peso = "font-weight:800" if codigo == recorte else ""
            itens.append(
                f'<div class="medidor" style="--cor:{T.reservatorio}"><div class="linha">'
                f'<span class="nome" style="{peso}">{RECORTES[codigo]}</span>'
                f'<span class="num">{fmt(valor, 1)}%</span></div>'
                f'<div class="trilho"><div style="width:{min(valor, 100):.1f}%"></div></div>'
                f"{texto_delta}</div>"
            )
        html(f'<div class="medidores">{"".join(itens)}</div>')
        if not com_ear.empty and pd.notna(ear_ant):
            direcao = "acima" if ear >= ear_ant else "abaixo"
            destaque(
                f"{nome_recorte} está com <b>{fmt(ear, 1)}%</b> da capacidade, "
                f"{fmt(abs(ear - ear_ant), 1)} p.p. {direcao} de um ano atrás."
            )

# ------------------------------------------------------------------- mapa
with aba_mapa:
    clima = dados.get("clima_capitais_mensal")
    if clima is None or clima.empty:
        st.info("A tabela gold `clima_capitais_mensal` ainda não existe. Rode `datalake gold`.")
    else:
        variavel = (
            st.segmented_control(
                "Variável",
                ["Temperatura máxima", "Chuva"],
                default="Temperatura máxima",
                key="variavel_mapa",
            )
            or "Temperatura máxima"
        )
        meses = clima[clima["mes"] > inicio - timedelta(days=31)].sort_values("mes")
        meses = meses.assign(tmax_dias=meses["temp_max_c"] * meses["dias"])
        chaves = ["cod_ibge", "capital", "uf", "estado", "subsistema", "latitude", "longitude"]
        cap = (
            meses.groupby(chaves, dropna=False)
            .agg(
                dias=("dias", "sum"),
                tmax_dias=("tmax_dias", "sum"),
                chuva=("chuva_mm", "sum"),
                populacao=("populacao", "last"),
            )
            .reset_index()
        )
        cap["temp_max_c"] = cap["tmax_dias"] / cap["dias"]
        cap["chuva_mes"] = cap["chuva"] / cap["dias"] * 30.4
        if variavel == "Chuva":
            coluna, unidade, rampa, casas = "chuva_mes", " mm/mês", T.rampa_chuva, 0
            titulo_ranking = "Capitais mais chuvosas"
        else:
            coluna, unidade, rampa, casas = "temp_max_c", " °C", T.rampa_calor, 1
            titulo_ranking = "Capitais mais quentes"
        escala = [[i / (len(rampa) - 1), cor] for i, cor in enumerate(rampa)]
        cmin, cmax = float(cap[coluna].min()), float(cap[coluna].max())
        pop = cap["populacao"].fillna(cap["populacao"].median())
        cap["tamanho"] = 9 + 25 * np.sqrt(pop / pop.max())
        no_recorte = (  # Boa Vista (RR) não pertence a nenhum subsistema do SIN
            cap["subsistema"].notna() if recorte == "SIN" else cap["subsistema"] == recorte
        )

        esq, dir_ = st.columns([3, 1.25], gap="medium")
        with esq, cartao("mapa"):
            cabecalho(
                f"{variavel} nas capitais",
                f"Média de {periodo.lower()} · em destaque, as capitais de {nome_recorte}",
            )
            fig = go.Figure()
            for mascara, opacidade, barra in ((~no_recorte, 0.3, False), (no_recorte, 0.95, True)):
                parte = cap[mascara]
                if parte.empty:
                    continue
                fig.add_trace(
                    go.Scattermap(
                        lat=parte["latitude"],
                        lon=parte["longitude"],
                        mode="markers",
                        marker=dict(
                            size=parte["tamanho"],
                            color=parte[coluna],
                            colorscale=escala,
                            cmin=cmin,
                            cmax=cmax,
                            opacity=opacidade,
                            showscale=barra,
                            colorbar=dict(
                                title=dict(text=unidade.strip(), font=dict(color=T.texto2)),
                                tickfont=dict(color=T.texto2),
                                thickness=10,
                                len=0.55,
                                x=0.99,
                                xanchor="right",
                                y=0.04,
                                yanchor="bottom",
                                outlinewidth=0,
                                bgcolor="rgba(0,0,0,0)",
                            ),
                        ),
                        customdata=np.stack(
                            [
                                parte["capital"],
                                parte["uf"],
                                parte[coluna],
                                pop[mascara] / 1e6,
                                parte["subsistema"].fillna("sistema isolado"),
                            ],
                            axis=-1,
                        ),
                        hovertemplate=(
                            "<b>%{customdata[0]} (%{customdata[1]})</b><br>"
                            f"{variavel}: %{{customdata[2]:.{casas}f}}{unidade}<br>"
                            "Subsistema: %{customdata[4]}<br>"
                            "População do estado: %{customdata[3]:.1f} mi<extra></extra>"
                        ),
                        showlegend=False,
                    )
                )
            fig.update_layout(
                height=600,
                margin=dict(l=0, r=0, t=0, b=0),
                paper_bgcolor="rgba(0,0,0,0)",
                map=dict(style=T.mapa, center=dict(lat=-15.4, lon=-52.6), zoom=3.25),
                separators=",.",
                hoverlabel=dict(bgcolor=T.cartao2, bordercolor=T.borda, font=dict(color=T.texto)),
            )
            mostrar(fig)
            nota(
                "Tamanho do círculo: população do estado (IBGE). Boa Vista (RR) fica fora do "
                "SIN, num sistema isolado. Clima diário da Open-Meteo (reanálise ERA5)."
            )

        with dir_, cartao("ranking"):
            cabecalho(titulo_ranking, f"Média de {periodo.lower()}")
            topo10 = cap.sort_values(coluna, ascending=False).head(10)
            itens = "".join(
                f'<div class="item"><span class="pos">{i}</span><span>{escape(r.capital)}'
                f'<span class="uf">{r.uf}</span></span>'
                f'<span class="v">{fmt(getattr(r, coluna), casas)}{unidade}</span></div>'
                for i, r in enumerate(topo10.itertuples(), start=1)
            )
            html(f'<div class="ranking">{itens}</div>')
            mais = cap.loc[cap[coluna].idxmax()]
            menos = cap.loc[cap[coluna].idxmin()]
            destaque(
                f"<b>{escape(mais.capital)}</b> lidera com {fmt(mais[coluna], casas)}{unidade}; "
                f"{escape(menos.capital)} fica no outro extremo, com "
                f"{fmt(menos[coluna], casas)}{unidade}."
            )

# ------------------------------------------------------------------ dados
with aba_dados:
    colunas = {
        "data": "Data",
        "carga_mwmed": "Carga (MWmed)",
        "hidraulica_mwmed": "Hidráulica",
        "termica_mwmed": "Térmica",
        "eolica_mwmed": "Eólica",
        "solar_mwmed": "Solar",
        "ear_percentual": "EAR (%)",
        "temp_max_c": "Temp. máx. (°C)",
        "chuva_mm": "Chuva (mm)",
    }
    tabela = janela[list(colunas)].sort_values("data", ascending=False)
    esq, dir_ = st.columns([3, 1.25], gap="medium")
    with esq, cartao("tabela"):
        cabecalho(
            f"energia_diaria · {nome_recorte}",
            f"{len(tabela)} dias de {periodo.lower()}, do mais recente ao mais antigo",
        )

        def celula(coluna: str, valor) -> str:
            if pd.isna(valor):
                return "–"
            if coluna == "data":
                return f"{valor:%d/%m/%Y}"
            casas = 1 if coluna in ("ear_percentual", "temp_max_c", "chuva_mm") else 0
            return fmt(valor, casas)

        cabeca = "".join(f"<th>{nome}</th>" for nome in colunas.values())
        corpo = "".join(
            "<tr>" + "".join(f"<td>{celula(c, getattr(r, c))}</td>" for c in colunas) + "</tr>"
            for r in tabela.itertuples()
        )
        html(
            f'<div class="tabela"><table><thead><tr>{cabeca}</tr></thead>'
            f"<tbody>{corpo}</tbody></table></div>"
        )
        st.download_button(
            "Baixar CSV",
            tabela.to_csv(index=False).encode("utf-8"),
            file_name=f"energia_diaria_{recorte}.csv",
            mime="text/csv",
            icon=":material/download:",
        )

    with dir_, cartao("qualidade"):
        if qualidade is not None and not qualidade.empty:
            quando = pd.to_datetime(qualidade["execucao"].max(), format="%Y%m%dT%H%M%S")
            cabecalho("Qualidade", f"Última execução em {quando:%d/%m/%Y %H:%M} UTC")
            itens = "".join(
                f'<div class="{"" if r.ok else "falha"}">{escape(r.checagem)}</div>'
                for r in qualidade.sort_values(["camada", "checagem"]).itertuples()
            )
            html(f'<div class="checagens" style="grid-template-columns:1fr">{itens}</div>')
        else:
            cabecalho("Qualidade", "Nenhuma execução registrada ainda")

html(
    '<div class="rodape-fontes">Fontes: <a href="https://dados.ons.org.br">ONS, dados abertos</a> '
    '(CC-BY) · <a href="https://servicodados.ibge.gov.br/api/docs">IBGE</a> · '
    '<a href="https://open-meteo.com">Open-Meteo</a> (CC-BY 4.0, reanálise ERA5). '
    "Mapa: © OpenStreetMap, © CARTO.</div>"
)
