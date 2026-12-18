"""Temas claro e escuro: cores, CSS do painel e estilo dos gráficos Plotly.

As cores das fontes de energia são as quatro primeiras da paleta categórica
validada para daltonismo (azul, laranja, água, amarelo), em tons próprios para
cada fundo. O escuro segue a identidade visual do perfil (violeta e ciano).
"""

from __future__ import annotations

from dataclasses import dataclass

import plotly.graph_objects as go

SANS = "'Segoe UI', Inter, Roboto, 'Helvetica Neue', Arial, sans-serif"
MONO = "'JetBrains Mono', 'Cascadia Code', Consolas, 'SF Mono', Menlo, monospace"


@dataclass(frozen=True)
class Tema:
    nome: str
    fundo: str
    cartao: str
    cartao2: str
    borda: str
    texto: str
    texto2: str
    grade: str
    eixo: str
    acento: str
    acento_fundo: str
    carga: str
    temperatura: str
    reservatorio: str
    renovavel: str
    anteriores: str
    faixa: str
    bom: str
    ruim: str
    fontes: dict[str, str]
    rampa_calor: tuple[str, ...]
    rampa_chuva: tuple[str, ...]
    rampa_geracao: tuple[str, ...]
    mapa: str


ESCURO = Tema(
    nome="escuro",
    fundo="#0a0b10",
    cartao="#11131b",
    cartao2="#181b28",
    borda="#23273a",
    texto="#e6e7ee",
    texto2="#8b90a7",
    grade="#1c2030",
    eixo="#2e3347",
    acento="#a78bfa",
    acento_fundo="rgba(167, 139, 250, 0.12)",
    carga="#a78bfa",
    temperatura="#fb923c",
    reservatorio="#22d3ee",
    renovavel="#4ade80",
    anteriores="#4a5068",
    faixa="rgba(139, 144, 167, 0.16)",
    bom="#4ade80",
    ruim="#f87171",
    fontes={"hidraulica": "#338ced", "termica": "#e76624", "eolica": "#00a888", "solar": "#d28e05"},
    # No escuro, mais intenso = mais claro.
    rampa_calor=("#7a3412", "#b4481b", "#e2662a", "#f8a062", "#ffd3ad"),
    rampa_chuva=("#1d4470", "#21639f", "#2f86c9", "#5fb3ea", "#b2e0ff"),
    rampa_geracao=("#2a2346", "#4b3a87", "#7559c9", "#a78bfa", "#ddd3ff"),
    mapa="carto-darkmatter",
)

CLARO = Tema(
    nome="claro",
    fundo="#f4f5f9",
    cartao="#ffffff",
    cartao2="#f0f1f6",
    borda="#e2e4ee",
    texto="#191b24",
    texto2="#5d6275",
    grade="#eceef4",
    eixo="#c9ccd8",
    acento="#7c3aed",
    acento_fundo="rgba(124, 58, 237, 0.08)",
    carga="#7c3aed",
    temperatura="#ea580c",
    reservatorio="#0891b2",
    renovavel="#16a34a",
    anteriores="#b8bcc8",
    faixa="rgba(93, 98, 117, 0.14)",
    bom="#15803d",
    ruim="#dc2626",
    fontes={"hidraulica": "#257de0", "termica": "#f47230", "eolica": "#00b894", "solar": "#f2a600"},
    rampa_calor=("#fdba74", "#fb8a3c", "#ea580c", "#b93d0b", "#7c2d12"),
    rampa_chuva=("#7cc8f2", "#38a6e8", "#0284c7", "#075985", "#0c3a5e"),
    rampa_geracao=("#ebe5fd", "#c3b2f7", "#9a7bec", "#6d3fd6", "#43188f"),
    mapa="carto-positron",
)

TEMAS = {"escuro": ESCURO, "claro": CLARO}


def estilo(fig: go.Figure, t: Tema, altura: int, legenda: bool = True) -> go.Figure:
    fig.update_layout(
        height=altura,
        margin=dict(l=4, r=12, t=8, b=4),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=SANS, size=12, color=t.texto2),
        separators=",.",
        showlegend=legenda,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            x=0,
            title=None,
            font=dict(color=t.texto2),
            bgcolor="rgba(0,0,0,0)",
        ),
        hoverlabel=dict(bgcolor=t.cartao2, bordercolor=t.borda, font=dict(color=t.texto)),
    )
    fig.update_xaxes(
        showgrid=False,
        linecolor=t.eixo,
        tickcolor=t.eixo,
        zeroline=False,
        automargin=True,
        tickfont=dict(color=t.texto2),
        title_font=dict(color=t.texto2),
    )
    fig.update_yaxes(
        gridcolor=t.grade,
        gridwidth=1,
        zeroline=False,
        linecolor=t.grade,
        automargin=True,
        tickfont=dict(color=t.texto2),
        title_font=dict(color=t.texto2),
    )
    fig.update_annotations(font_color=t.texto)
    return fig


def css(t: Tema) -> str:
    return f"""<style>
:root {{
  --fundo: {t.fundo}; --cartao: {t.cartao}; --cartao2: {t.cartao2}; --borda: {t.borda};
  --texto: {t.texto}; --texto2: {t.texto2}; --acento: {t.acento};
  --acento-fundo: {t.acento_fundo}; --bom: {t.bom}; --ruim: {t.ruim};
  --sans: {SANS}; --mono: {MONO};
}}
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{
  background: var(--fundo) !important; color: var(--texto);
}}
[data-testid="stHeader"] {{ background: transparent !important; }}
[data-testid="stDecoration"] {{ display: none; }}
.block-container, [data-testid="stMainBlockContainer"] {{
  padding-top: 1.6rem !important; padding-bottom: 3rem !important; max-width: 1320px;
}}
.stApp, .stApp p, .stApp li, .stApp label, .stApp input {{ font-family: var(--sans); }}
.stApp p, .stApp li {{ color: var(--texto); }}
.stApp a {{ color: var(--acento); }}
[data-testid="stWidgetLabel"] p {{
  color: var(--texto2) !important; font: 600 11px var(--mono) !important;
  letter-spacing: .08em; text-transform: uppercase;
}}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{
  color: var(--texto2) !important;
}}

/* caixa de seleção e lista (react-aria) */
[data-testid="stSelectbox"] [role="group"] {{
  background: var(--cartao) !important; border-color: var(--borda) !important;
}}
[data-testid="stSelectbox"] [role="group"]:focus-within {{
  border-color: var(--acento) !important;
}}
[data-testid="stSelectbox"] input {{ color: var(--texto) !important; }}
[data-testid="stSelectbox"] button {{ color: var(--texto2) !important; }}
[data-testid="stSelectboxVirtualDropdown"] {{
  background: var(--cartao) !important; border: 1px solid var(--borda) !important;
}}
[data-testid="stSelectboxVirtualDropdown"] [role="option"] {{
  color: var(--texto) !important; background: transparent !important;
}}
[data-testid="stSelectboxVirtualDropdown"] [role="option"][data-focused="true"],
[data-testid="stSelectboxVirtualDropdown"] [role="option"][data-selected="true"] {{
  background: var(--cartao2) !important;
}}

/* botões segmentados (tema, período, variável do mapa) */
button[data-variant="segmented_control"] {{
  background: var(--cartao) !important; color: var(--texto2) !important;
  border-color: var(--borda) !important;
}}
button[data-variant="segmented_control"] * {{ color: inherit !important; }}
button[data-variant="segmented_control"]:hover {{ color: var(--texto) !important; }}
button[data-variant="segmented_control"][aria-checked="true"] {{
  background: var(--acento-fundo) !important; color: var(--acento) !important;
  border-color: var(--acento) !important; z-index: 1;
}}
[data-testid="stDownloadButton"] button {{
  background: var(--cartao2) !important; color: var(--texto) !important;
  border: 1px solid var(--borda) !important;
}}
[data-testid="stDownloadButton"] button:hover {{ border-color: var(--acento) !important; }}
[data-testid="stDownloadButton"] button * {{ color: inherit !important; }}
[data-testid="stButton"] button {{
  background: var(--cartao) !important; color: var(--texto) !important;
  border: 1px solid var(--borda) !important;
}}
[data-testid="stButton"] button:hover {{
  border-color: var(--acento) !important; color: var(--acento) !important;
}}
[data-testid="stButton"] button * {{ color: inherit !important; }}

/* abas */
[role="tablist"] {{ gap: 22px; border-bottom: 1px solid var(--borda); }}
[data-testid="stTab"] p {{
  color: var(--texto2) !important; font-weight: 600 !important; font-size: 15px !important;
}}
[data-testid="stTab"]:hover p, [data-testid="stTab"][aria-selected="true"] p {{
  color: var(--texto) !important;
}}
[data-testid="stTab"] .react-aria-SelectionIndicator {{
  background: var(--acento) !important; height: 3px !important; border-radius: 3px 3px 0 0;
}}
[data-testid="stTabPanel"] {{ padding-top: 6px; }}
[data-testid="stAlert"] > div {{
  background: var(--cartao2) !important; color: var(--texto) !important;
  border: 1px solid var(--borda);
}}
[data-testid="stAlert"] p {{ color: var(--texto) !important; }}

/* contêineres com borda viram cartões */
div[class*="st-key-cartao"] {{
  background: var(--cartao) !important; border: 1px solid var(--borda) !important;
  border-radius: 14px !important;
}}

/* componentes em HTML */
.topo {{ display: flex; flex-direction: column; gap: 6px; }}
.kicker {{
  font: 700 12px var(--mono); letter-spacing: .14em; color: var(--acento);
  text-transform: uppercase;
}}
.kicker::before {{ content: ""; display: inline-block; width: 4px; height: 12px;
  background: var(--acento); margin-right: 10px; vertical-align: -1px; border-radius: 2px; }}
.topo .titulo {{ font: 800 38px/1.1 var(--sans); color: var(--texto); margin: 2px 0 0; }}
.topo .sub {{ color: var(--texto2); font-size: 15px; max-width: 860px; margin: 0; }}
.selos {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 6px; }}
.selo {{
  font: 600 11.5px var(--mono); color: var(--texto2); border: 1px solid var(--borda);
  background: var(--cartao); padding: 4px 10px; border-radius: 999px;
}}
.selo.ok {{ color: var(--bom); }}
.selo.ok::before {{ content: "●"; margin-right: 6px; }}

.kpis {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }}
@media (max-width: 900px) {{ .kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
.kpi {{
  background: var(--cartao); border: 1px solid var(--borda); border-radius: 14px;
  padding: 16px 18px 12px; display: flex; flex-direction: column; gap: 4px;
  border-top: 3px solid var(--cor);
}}
.kpi .rotulo {{ font: 600 11px var(--mono); letter-spacing: .08em; color: var(--texto2);
  text-transform: uppercase; }}
.kpi .valor {{ font: 700 30px/1.15 var(--sans); color: var(--texto); }}
.kpi .valor small {{ font-size: 14px; font-weight: 500; color: var(--texto2); margin-left: 4px; }}
.kpi .delta {{ font-size: 12.5px; color: var(--texto2); }}
.kpi .delta b {{ font-weight: 700; }}
.kpi .delta.bom b {{ color: var(--bom); }}
.kpi .delta.ruim b {{ color: var(--ruim); }}
.kpi svg {{ width: 100%; height: 44px; margin-top: 4px; }}
.kpi .rodape {{ font: 500 10.5px var(--mono); color: var(--texto2); letter-spacing: .04em; }}

.cab {{ margin: 2px 0 6px; }}
.cab h3 {{ font: 700 17px var(--sans); color: var(--texto); margin: 0; padding: 0; }}
.cab p {{ color: var(--texto2); font-size: 13px; margin: 2px 0 0; }}
.nota {{ color: var(--texto2); font-size: 12px; margin: 4px 0 0; }}

.destaque {{
  border: 1px solid var(--borda); border-left: 3px solid var(--acento);
  background: var(--acento-fundo); border-radius: 10px; padding: 12px 16px;
  color: var(--texto); font-size: 15px;
}}
.destaque b {{ color: var(--acento); }}

.segbar {{ display: flex; gap: 2px; height: 28px; margin: 6px 0 10px; }}
.segbar > div {{ border-radius: 4px; min-width: 2px; }}
.segbar-rot {{ font: 600 11px var(--mono); letter-spacing: .06em; color: var(--texto2);
  text-transform: uppercase; margin-top: 12px; }}
.legenda {{ display: flex; flex-wrap: wrap; gap: 14px; font-size: 12.5px; color: var(--texto2); }}
.legenda span::before {{ content: ""; display: inline-block; width: 10px; height: 10px;
  border-radius: 3px; background: var(--cor); margin-right: 6px; vertical-align: -1px; }}

.medidores {{ display: flex; flex-direction: column; gap: 14px; }}
.medidor .linha {{ display: flex; justify-content: space-between; align-items: baseline; }}
.medidor .nome {{ color: var(--texto); font-weight: 600; font-size: 14px; }}
.medidor .num {{ color: var(--texto); font: 700 16px var(--sans); }}
.medidor .trilho {{ height: 8px; border-radius: 999px; background: var(--cartao2);
  margin: 6px 0 4px; overflow: hidden; }}
.medidor .trilho > div {{ height: 100%; border-radius: 999px; background: var(--cor); }}
.medidor .delta {{ font-size: 12px; color: var(--texto2); }}
.medidor .delta.bom b {{ color: var(--bom); }}
.medidor .delta.ruim b {{ color: var(--ruim); }}

.tabela {{
  max-height: 520px; overflow: auto; border: 1px solid var(--borda); border-radius: 10px;
}}
.tabela table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
.tabela th {{ position: sticky; top: 0; background: var(--cartao2); color: var(--texto2);
  font: 600 11px var(--mono); letter-spacing: .06em; text-transform: uppercase;
  text-align: right; padding: 9px 12px; border-bottom: 1px solid var(--borda); }}
.tabela td {{ color: var(--texto); padding: 7px 12px; text-align: right;
  border-bottom: 1px solid var(--borda); font-variant-numeric: tabular-nums; }}
.tabela th:first-child, .tabela td:first-child {{ text-align: left; }}
.tabela tr:last-child td {{ border-bottom: none; }}
.tabela .barra {{ display: inline-block; height: 8px; border-radius: 4px; background: var(--acento);
  margin-right: 8px; vertical-align: 0; opacity: .85; }}

.ranking {{ display: flex; flex-direction: column; gap: 9px; }}
.ranking .item {{ display: grid; grid-template-columns: 22px 1fr auto; gap: 8px;
  align-items: center; font-size: 13.5px; color: var(--texto); }}
.ranking .pos {{ font: 700 11px var(--mono); color: var(--texto2); }}
.ranking .uf {{ color: var(--texto2); font: 600 11px var(--mono); margin-left: 6px; }}
.ranking .v {{ font-weight: 700; font-variant-numeric: tabular-nums; }}

.trilha {{ font: 600 11.5px var(--mono); letter-spacing: .07em; color: var(--texto2);
  text-transform: uppercase; margin: 0 0 2px; }}
.trilha span + span::before {{ content: "›"; margin: 0 8px; }}
.trilha span:last-child {{ color: var(--acento); }}
.fichas {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px;
  margin: 4px 0 14px; }}
.ficha {{ background: var(--cartao2); border: 1px solid var(--borda); border-radius: 10px;
  padding: 10px 12px; display: flex; flex-direction: column; gap: 2px; }}
.ficha .rotulo {{ font: 600 10.5px var(--mono); letter-spacing: .06em; color: var(--texto2);
  text-transform: uppercase; }}
.ficha .valor {{ font: 700 21px/1.2 var(--sans); color: var(--texto);
  font-variant-numeric: tabular-nums; }}
.ficha .valor small {{ font-size: 12px; font-weight: 500; color: var(--texto2); margin-left: 3px; }}
.ficha .extra {{ font-size: 11.5px; color: var(--texto2); }}
.ranking .item.atual {{ color: var(--acento); font-weight: 700; }}
.sub-rot {{ font: 600 11px var(--mono); letter-spacing: .06em; color: var(--texto2);
  text-transform: uppercase; margin: 0 0 8px; }}

.checagens {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px 18px; }}
.checagens div {{ font-size: 12.5px; color: var(--texto2); }}
.checagens div::before {{ content: "✓"; color: var(--bom); font-weight: 700; margin-right: 8px; }}
.checagens div.falha::before {{ content: "!"; color: var(--ruim); }}
.maplibregl-ctrl-attrib {{
  background: var(--cartao) !important; color: var(--texto2) !important;
}}
.maplibregl-ctrl-attrib a {{ color: var(--texto2) !important; }}
.maplibregl-ctrl-attrib-button {{ filter: {"invert(1)" if t.nome == "escuro" else "none"}; }}
.rodape-fontes {{ color: var(--texto2); font-size: 12px; margin-top: 18px; }}
</style>"""
