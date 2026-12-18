# Data lake de energia e clima

[![CI](https://github.com/gbcode98/datalake-duckdb/actions/workflows/ci.yml/badge.svg)](https://github.com/gbcode98/datalake-duckdb/actions/workflows/ci.yml)

Data lake construído do zero com ferramentas open source, alimentado por **três fontes públicas reais**:
o Operador Nacional do Sistema Elétrico (ONS), o IBGE e o Open-Meteo. Todo dia o Airflow baixa os dados,
o DuckDB transforma direto no armazenamento S3 (camadas bronze, silver e gold), checagens de qualidade
barram dado ruim e um painel em Streamlit responde:

- Quanto a carga de energia sobe quando esquenta, em cada região do país?
- De onde vem a energia: hidráulica, térmica, eólica ou solar, e como isso muda mês a mês?
- Como estão os reservatórios das hidrelétricas em relação ao ano passado?
- Quais capitais são as mais quentes e as mais chuvosas?

![Painel no tema escuro: indicadores com mini-gráficos, carga e temperatura, comparação ano a ano e sensibilidade ao calor](docs/painel.png)

## Arquitetura

```mermaid
flowchart LR
    subgraph fontes["Fontes públicas"]
        ONS["ONS<br/>carga, geração por fonte,<br/>reservatórios"]
        IBGE["IBGE<br/>estados, capitais,<br/>população"]
        OM["Open-Meteo<br/>clima diário<br/>das 27 capitais"]
    end
    subgraph lake["Data lake: RustFS (S3)"]
        B[("bronze<br/>dados como vieram")]
        S[("silver<br/>Parquet limpo e tipado")]
        G[("gold<br/>tabelas de análise")]
    end
    AF{{"Airflow<br/>DAG diária"}}
    ONS --> B
    IBGE --> B
    OM --> B
    B -- "DuckDB" --> S
    S -- "checagens de qualidade" --> G
    G -- "DuckDB" --> P["Painel<br/>Streamlit"]
    AF -.-> lake
```

| Peça | Ferramenta | Papel |
|---|---|---|
| Armazenamento | [RustFS](https://github.com/rustfs/rustfs) 1.0.7 | Object storage compatível com S3 |
| Processamento | [DuckDB](https://duckdb.org) | Lê JSON e Parquet direto do S3 e grava Parquet particionado |
| Orquestração | [Apache Airflow](https://airflow.apache.org) 3.4 | DAG diária com tarefas mapeadas, novas tentativas e LocalExecutor |
| Ingestão | Python (`requests`, `pyarrow`) | Clientes das APIs e escrita do bronze |
| Visualização | [Streamlit](https://streamlit.io) + Plotly | Painel que lê a camada gold |
| Qualidade e testes | SQL, pytest, ruff, GitHub Actions | Checagens no pipeline, testes sem internet e teste ponta a ponta com Docker |

## Fontes de dados

| Fonte | O que entra no lake | Formato e atualização | Licença |
|---|---|---|---|
| [ONS, dados abertos](https://dados.ons.org.br) | Carga diária, balanço horário de geração por fonte e energia armazenada nos reservatórios, por subsistema | Um Parquet por ano num bucket S3 público, listado no catálogo CKAN. Atualizado todo dia | CC-BY |
| [IBGE, API de dados](https://servicodados.ibge.gov.br/api/docs) | Estados, nome e centroide das capitais, população estimada por estado (SIDRA, tabela 6579) | JSON. Anual | Dados públicos |
| [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api) | Temperatura, chuva, radiação solar e vento diários das 27 capitais | JSON (reanálise ERA5). Diário | CC-BY 4.0, uso não comercial |

O clima de cada capital representa o seu estado. A média de cada subsistema do ONS (Norte, Nordeste, Sul e
Sudeste/Centro-Oeste) é ponderada pela população dos estados que ele atende.

## Camadas

**bronze**: o dado como chegou, para poder reprocessar tudo sem chamar as APIs de novo.

| Caminho | Conteúdo |
|---|---|
| `bronze/ons/<conjunto>/ano=AAAA/dados.parquet` | Espelho do arquivo anual do ONS, mais um `_manifesto.json` com a versão (ETag) de cada ano |
| `bronze/ibge/<entidade>/ingestao=<data-hora>/dados.jsonl.gz` | Resposta da API, um registro por linha |
| `bronze/open_meteo/clima_diario/ingestao=<data-hora>/dados.jsonl.gz` | Uma linha por capital e bloco de datas |

**silver**: tabelas limpas, tipadas e sem duplicatas, em Parquet com compressão zstd.

| Tabela | Grão |
|---|---|
| `estados` | UF, com região, capital, centroide e subsistema |
| `populacao_estados` | UF e ano |
| `carga_diaria` | Subsistema e dia |
| `geracao_horaria` | Subsistema e hora (particionada por ano) |
| `reservatorios_diario` | Subsistema e dia |
| `clima_diario` | Capital e dia |

**gold**: o que o painel consome.

| Tabela | O que responde |
|---|---|
| `energia_diaria` | Carga, geração por fonte, reservatórios e clima ponderado, por subsistema e dia, mais o total do SIN |
| `matriz_mensal` | Geração mensal por fonte (GWh) e participação de cada fonte |
| `sensibilidade_clima` | Quantos MW médios a carga varia por grau de temperatura máxima, por subsistema e ano |
| `clima_capitais_mensal` | Temperatura e chuva de cada capital por mês, com coordenadas e população do estado (para o mapa) |

Desde 2022 o lake ocupa cerca de 12 MB no bronze e 5 MB no silver (174 mil linhas horárias de geração).

## Painel

O painel lê só a camada gold e se organiza em abas: **Carga e clima**, **Geração**, **Reservatórios**,
**Mapa das capitais** e **Dados**. O filtro de subsistema e período vale para todas.

- **Tema claro e escuro** num botão no topo. A escolha fica na URL (`?tema=claro`), então um link
  compartilhado abre no mesmo tema. Cada tema tem a própria paleta; as cores das fontes de energia
  foram checadas para daltonismo e vêm sempre com legenda e rótulo.
- **Indicadores com mini-gráficos** dos últimos 90 dias e a variação contra um ano antes.
- **Comparação ano a ano** da carga e dos reservatórios: o ano atual contra o anterior e a faixa
  (mínimo e máximo) dos anos anteriores, com um resumo em texto do que mudou.
- **Mapa das 27 capitais** com temperatura máxima ou chuva do período, tamanho pela população do
  estado e destaque para as capitais do subsistema escolhido.
- **Dados** em tabela, com download em CSV e o resultado da última execução de cada checagem de qualidade.

![Painel no tema claro, aba do mapa das capitais com a temperatura máxima média e o ranking das mais quentes](docs/painel-claro.png)

## Decisões de engenharia

- **Ingestão incremental.** Antes de baixar um arquivo do ONS, o pipeline compara a ETag com a do
  manifesto e só baixa o que mudou: num dia comum, só o arquivo do ano corrente. O clima busca só os dias
  novos, com 10 dias de margem para revisões da reanálise.
- **Reprocessável e idempotente.** O bronze guarda cada ingestão. A silver fica com a versão mais recente de
  cada registro (`QUALIFY row_number() ...`) e cada tabela silver ou gold é reconstruída inteira.
  Rodar de novo não duplica nada.
- **Dados reais são sujos, e o pipeline trata isso.** O ONS grava o código do subsistema com espaço
  (`"SE "`), publicou o balanço de 2022 com os números como texto e mistura linhas do SIN com as dos
  subsistemas, e há geração negativa por ruído de medição. Cada caso é tratado na silver e coberto por teste.
- **Qualidade barra o pipeline.** São 23 checagens em SQL: chave única, faixas válidas, dias faltando e
  consistência entre conjuntos (a média da carga horária confere com a carga diária; o percentual dos
  reservatórios confere com EAR / EAR máxima). Falha grave interrompe a DAG antes do gold. O resultado
  fica gravado no lake e aparece no painel.
- **SQL do DuckDB onde ele ajuda.** `ASOF JOIN` usa a estimativa de população mais recente (o IBGE não
  publica todo ano), `GROUPING SETS` calcula subsistemas e o total do SIN numa passada, `UNPIVOT` monta
  a matriz por fonte, `weighted_avg` faz a média ponderada e `regr_slope` calcula a sensibilidade.
- **Mesmo código com ou sem Airflow.** A DAG só define a ordem. As etapas ficam no pacote `datalake`,
  testáveis e executáveis pela linha de comando.
- **Armazenamento trocável.** A MinIO parou de publicar a imagem Docker, então o projeto usa o RustFS.
  Como o código fala S3 puro, apontar para AWS S3 ou MinIO é questão de mudar `LAKE_URI` e
  `S3_ENDPOINT`. Com `LAKE_URI=./lake`, tudo roda em disco local.

## Como rodar

### Com Docker (stack completa)

Requisitos: Docker com pelo menos 4 GB de memória (recomendação do Airflow).

```bash
git clone https://github.com/gbcode98/datalake-duckdb.git
cd datalake-duckdb
cp .env.example .env   # opcional: credenciais e ano inicial
docker compose up -d --build
```

| Serviço | Endereço | Acesso |
|---|---|---|
| Airflow | http://localhost:8080 | `airflow` / `airflow` |
| Painel | http://localhost:8501 | |
| Console do RustFS | http://localhost:9001 | credenciais do `.env` (`datalake` / `datalake-local-secret`) |

A DAG `datalake_energia_clima` roda todo dia às 14h (horário de Brasília). Para a primeira carga, abra a DAG
no Airflow e clique em **Trigger**: leva poucos minutos, quase todos esperando o limite de uso da API de clima.

### Sem Docker (lake em disco local)

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dashboard,dev]"

export LAKE_URI=./lake               # Windows (PowerShell): $env:LAKE_URI = "./lake"
datalake executar                    # pipeline completo
streamlit run app/dashboard.py       # painel
datalake consultar "SELECT * FROM sensibilidade_clima WHERE subsistema = 'SIN'"
```

### Configuração

| Variável | Padrão | Uso |
|---|---|---|
| `LAKE_URI` | `./lake` | `s3://bucket` ou diretório local |
| `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` | | Acesso ao S3 (no Docker já vêm configurados) |
| `ANO_INICIO` | `2022` | Primeiro ano carregado de todas as fontes |
| `CLIMA_DIAS_REPROCESSAR` | `10` | Margem de dias rebuscados na carga incremental de clima |

## Testes e CI

```bash
pytest          # 19 testes, sem internet
ruff check .
```

Os testes rodam o pipeline inteiro contra APIs falsas que imitam as manias reais do ONS (espaços no código,
números como texto, linhas do SIN, geração negativa) e conferem o total do SIN, a média ponderada, a
ingestão incremental e o bloqueio de dado ruim pela qualidade. O painel também é testado: abre sobre o lake
gerado nos testes, nos dois temas e em todos os subsistemas, sem erro.

No GitHub Actions, cada push roda lint e testes e depois um **teste ponta a ponta**: sobe o
`docker compose`, dispara a DAG pela API REST do Airflow contra as APIs reais, confere a camada gold e
verifica se o painel responde.

## Estrutura

```
├── dags/datalake_energia_clima.py   # DAG: só a ordem das etapas
├── src/datalake/
│   ├── config.py                    # variáveis de ambiente e dados de referência
│   ├── lake.py                      # S3 ou disco (pyarrow) e conexão DuckDB
│   ├── pipeline.py                  # ingestão, silver, gold e qualidade
│   ├── quality.py                   # checagens em SQL
│   ├── sources/                     # clientes do ONS, IBGE e Open-Meteo
│   ├── sql/silver/, sql/gold/       # transformações em SQL
│   └── cli.py                       # comando `datalake`
├── app/
│   ├── dashboard.py                 # painel Streamlit
│   └── tema.py                      # temas claro e escuro: cores, CSS e estilo dos gráficos
├── docker/                          # imagens do Airflow e do painel
├── docker-compose.yml               # RustFS, Postgres, Airflow e painel
├── scripts/e2e_airflow.py           # teste ponta a ponta do CI
└── tests/
```

## Limitações

- O clima das capitais representa cada estado. Ele explica bem a carga, mas não o clima onde ficam as
  usinas eólicas e solares.
- A sensibilidade ao calor é uma regressão linear simples em dias úteis, sem descontar feriados,
  crescimento da demanda ou sazonalidade.
- Roraima fica fora da média de clima: o estado foi atendido por sistema isolado durante boa parte do
  período analisado.
- A API gratuita do Open-Meteo é para uso não comercial.

## Licença

Código sob [MIT](LICENSE). Os dados seguem as licenças das fontes listadas acima.
