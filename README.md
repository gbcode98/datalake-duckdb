# Data lake de energia e clima

[![CI](https://github.com/gbcode98/datalake-duckdb/actions/workflows/ci.yml/badge.svg)](https://github.com/gbcode98/datalake-duckdb/actions/workflows/ci.yml)

Data lake construído do zero com ferramentas open source, alimentado por **quatro fontes públicas reais**:
o Operador Nacional do Sistema Elétrico (ONS), a Agência Nacional de Energia Elétrica (ANEEL), o IBGE e o
Open-Meteo. Todo dia o Airflow baixa os dados, o DuckDB transforma direto no armazenamento S3 (camadas
bronze, silver e gold), checagens de qualidade barram dado ruim e um painel em Streamlit responde:

- Quanto a carga de energia sobe quando esquenta, em cada região do país?
- De onde vem a energia: hidráulica, térmica, eólica ou solar, e como isso muda mês a mês?
- Como estão os reservatórios das hidrelétricas em relação ao ano passado?
- Quais capitais são as mais quentes e as mais chuvosas?
- Onde estão os painéis solares de casas e empresas e as grandes usinas, do estado até o município?

![Painel no tema escuro: indicadores com mini-gráficos, carga e temperatura, comparação ano a ano e sensibilidade ao calor](docs/painel.png)

## Arquitetura

```mermaid
flowchart LR
    subgraph fontes["Fontes públicas"]
        ONS["ONS<br/>carga, geração por fonte,<br/>reservatórios"]
        ANEEL["ANEEL<br/>geração distribuída,<br/>usinas"]
        IBGE["IBGE<br/>estados, municípios,<br/>contornos, população"]
        OM["Open-Meteo<br/>clima diário<br/>das 27 capitais"]
    end
    subgraph lake["Data lake: RustFS (S3)"]
        B[("bronze<br/>dados como vieram")]
        S[("silver<br/>Parquet limpo e tipado")]
        G[("gold<br/>tabelas de análise")]
    end
    AF{{"Airflow<br/>DAG diária"}}
    ONS --> B
    ANEEL --> B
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
| Processamento | [DuckDB](https://duckdb.org) 2.0 | Lê JSON, CSV e Parquet direto do S3, grava Parquet particionado e faz as contas geográficas (extensão `spatial`) |
| Orquestração | [Apache Airflow](https://airflow.apache.org) 3.4 | DAG diária com tarefas mapeadas, novas tentativas e LocalExecutor |
| Ingestão | Python (`requests`, `pyarrow`) | Clientes das APIs e escrita do bronze |
| Visualização | [Streamlit](https://streamlit.io) + Plotly | Painel que lê a camada gold |
| Qualidade e testes | SQL, pytest, ruff, GitHub Actions | Checagens no pipeline, testes sem internet e teste ponta a ponta com Docker |

## Fontes de dados

| Fonte | O que entra no lake | Formato e atualização | Licença |
|---|---|---|---|
| [ONS, dados abertos](https://dados.ons.org.br) | Carga diária, balanço horário de geração por fonte e energia armazenada nos reservatórios, por subsistema | Um Parquet por ano num bucket S3 público, listado no catálogo CKAN. Atualizado todo dia | CC-BY |
| [ANEEL, dados abertos](https://dadosabertos.aneel.gov.br) | Micro e minigeração distribuída (cada sistema ligado à rede, com potência, fonte, classe de consumo e município) e as usinas do SIGA (potência, fase, coordenadas) | Parquet de 112 MB com 4,9 milhões de linhas e CSV, listados no catálogo CKAN. Atualizado todo dia | ODbL |
| [IBGE, API de dados](https://servicodados.ibge.gov.br/api/docs) | Estados, municípios, contornos (malhas) de estados e municípios, população estimada por estado e por município (SIDRA, tabela 6579) | JSON e GeoJSON. Anual | Dados públicos |
| [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api) | Temperatura, chuva, radiação solar e vento diários das 27 capitais | JSON (reanálise ERA5). Diário | CC-BY 4.0, uso não comercial |

O clima de cada capital representa o seu estado. A média de cada subsistema do ONS (Norte, Nordeste, Sul e
Sudeste/Centro-Oeste) é ponderada pela população dos estados que ele atende.

**Nenhum dado pessoal entra no lake.** A base de geração distribuída da ANEEL traz CPF ou CNPJ, nome e CEP
de quem instalou cada sistema. O pipeline agrega o arquivo já na ingestão (por município, fonte, porte,
classe de consumo e ano), sem ler essas colunas, e o arquivo original fica só numa pasta temporária. O SIGA
lista microusinas de pessoas físicas pelo nome do titular, então só entram usinas a partir de 1 MW. Os
testes conferem as duas regras.

## Camadas

**bronze**: o dado como chegou, para poder reprocessar tudo sem chamar as APIs de novo.

| Caminho | Conteúdo |
|---|---|
| `bronze/ons/<conjunto>/ano=AAAA/dados.parquet` | Espelho do arquivo anual do ONS, mais um `_manifesto.json` com a versão (ETag) de cada ano |
| `bronze/aneel/<conjunto>/referencia=<data>/dados.parquet` | Geração distribuída já agregada e usinas a partir de 1 MW, mais um `_manifesto.json` com a versão (ETag) do arquivo |
| `bronze/ibge/<entidade>/ingestao=<data-hora>/dados.jsonl.gz` | Resposta da API, um registro por linha (contornos em GeoJSON) |
| `bronze/open_meteo/clima_diario/ingestao=<data-hora>/dados.jsonl.gz` | Uma linha por capital e bloco de datas |

**silver**: tabelas limpas, tipadas e sem duplicatas, em Parquet com compressão zstd.

| Tabela | Grão |
|---|---|
| `estados` | UF, com região, capital, centroide e subsistema |
| `populacao_estados` | UF e ano |
| `municipios` | Município, com UF, região, contorno (`GEOMETRY`), área e um ponto interno |
| `contornos_uf` | UF, com contorno e área |
| `populacao_municipios` | Município e ano |
| `geracao_distribuida` | Município, fonte, porte, classe de consumo e ano do cadastro |
| `usinas` | Usina (código CEG), a partir de 1 MW |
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
| `geracao_municipio` | Geração distribuída e usinas de cada um dos 5.571 municípios, com população e kW por mil habitantes |
| `geracao_uf` | O mesmo, somado por estado |
| `usinas_mapa` | Cada usina com o município onde fica e como ele foi achado (coordenada ou cadastro) |
| `geracao_distribuida_anual` | Potência de geração distribuída que entrou por município e ano |
| `contornos_mapa` | Contornos de estados e municípios em GeoJSON, com a caixa envolvente, prontos para o mapa |

Desde 2022 o lake ocupa cerca de 14 MB no bronze, 7 MB no silver e 2 MB no gold (174 mil linhas horárias
de geração). Os 112 MB da base de geração distribuída da ANEEL viram 1,3 MB no bronze depois de agregados.

## Painel

O painel lê só a camada gold e se organiza em abas: **Carga e clima**, **Geração**, **Reservatórios**,
**Mapa das capitais**, **Geração no território** e **Dados**. O filtro de subsistema e período vale para
as abas do ONS.

- **Tema claro e escuro** num botão no topo. A escolha fica na URL (`?tema=claro`), então um link
  compartilhado abre no mesmo tema. Cada tema tem a própria paleta; as cores das fontes de energia
  foram checadas para daltonismo e vêm sempre com legenda e rótulo.
- **Indicadores com mini-gráficos** dos últimos 90 dias e a variação contra um ano antes.
- **Comparação ano a ano** da carga e dos reservatórios: o ano atual contra o anterior e a faixa
  (mínimo e máximo) dos anos anteriores, com um resumo em texto do que mudou.
- **Mapa das 27 capitais** com temperatura máxima ou chuva do período, tamanho pela população do
  estado e destaque para as capitais do subsistema escolhido.
- **Geração no território**: mapa do Brasil por estado. Um clique num estado abre os municípios dele, e um
  clique num município mostra o detalhe; os seletores fazem o mesmo e um botão volta um nível. A cor é a
  micro e minigeração distribuída por mil habitantes ou a potência total, e os pontos são as usinas de
  1 MW ou mais (em operação ou previstas), com área proporcional à potência. Ao lado ficam os números do
  recorte e o ranking; embaixo, quanto entrou por ano e as maiores usinas.
- **Dados** em tabela, com download em CSV e o resultado da última execução de cada checagem de qualidade.

![Painel no tema claro, aba do mapa das capitais com a temperatura máxima média e o ranking das mais quentes](docs/painel-claro.png)

![Aba Geração no território no tema escuro: municípios de Santa Catarina coloridos pela geração distribuída por mil habitantes, usinas por fonte e o ranking dos municípios](docs/territorio.png)

## Decisões de engenharia

- **Ingestão incremental.** Antes de baixar um arquivo do ONS ou da ANEEL, o pipeline compara a ETag com
  a do manifesto e só baixa o que mudou: num dia comum, só o arquivo do ano corrente do ONS. O clima busca
  só os dias novos, com 10 dias de margem para revisões da reanálise. O servidor da ANEEL recusa as
  leituras parciais em sequência do DuckDB (HTTP 503), então o arquivo grande vem num download só, em
  blocos, para uma pasta temporária.
- **Geografia no próprio DuckDB.** Com a extensão `spatial`, os contornos do IBGE viram `GEOMETRY`:
  `ST_MakeValid` corrige os dois contornos inválidos (o do Paraná e o de Nhamundá, AM),
  `ST_Area_Spheroid` calcula as áreas e `ST_Contains` acha o município de cada usina pelo ponto. A usina
  sem coordenada, ou que cai fora de todo contorno (as da costa, com o contorno simplificado), fica com o
  município do cadastro da ANEEL. O gold sai em GeoJSON, então o painel não precisa da extensão.
- **Reprocessável e idempotente.** O bronze guarda cada ingestão. A silver fica com a versão mais recente de
  cada registro (`QUALIFY row_number() ...`) e cada tabela silver ou gold é reconstruída inteira.
  Rodar de novo não duplica nada.
- **Dados reais são sujos, e o pipeline trata isso.** O ONS grava o código do subsistema com espaço
  (`"SE "`), publicou o balanço de 2022 com os números como texto e mistura linhas do SIN com as dos
  subsistemas, e há geração negativa por ruído de medição. Cada caso é tratado na silver e coberto por teste.
- **Qualidade barra o pipeline.** São 41 checagens em SQL: chave única, faixas válidas, dias faltando e
  consistência entre conjuntos (a média da carga horária confere com a carga diária; o percentual dos
  reservatórios confere com EAR / EAR máxima; a soma das áreas dos municípios confere com a dos estados;
  todo município da ANEEL existe no IBGE; os contornos são polígonos válidos). Falha grave interrompe a
  DAG antes do gold. O resultado fica gravado no lake e aparece no painel.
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
datalake consultar "SELECT municipio, gd_mw FROM geracao_municipio WHERE uf = 'SC' ORDER BY 2 DESC LIMIT 5"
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
pytest          # 30 testes, sem internet
ruff check .
```

Os testes rodam o pipeline inteiro contra APIs falsas que imitam as manias reais do ONS (espaços no código,
números como texto, linhas do SIN, geração negativa) e da ANEEL (CPF e nome na base de geração
distribuída, microusina de pessoa física, usina repetida, sem coordenada ou no mar, data 1900 para "sem
data"). Eles conferem o total do SIN, a média ponderada, a ingestão incremental, o bloqueio de dado ruim
pela qualidade, que nenhum dado pessoal chega ao lake e onde cada usina foi parar. O painel também é
testado: abre sobre o lake gerado nos testes, nos dois temas e em todos os subsistemas, e o mapa desce do
Brasil ao município e volta, sem erro.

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
│   ├── sources/                     # clientes do ONS, ANEEL, IBGE e Open-Meteo
│   ├── sql/bronze/                  # agregação da ANEEL na ingestão (sem dados pessoais)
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
- A base de geração distribuída não traz a data de conexão. A série por ano usa a data da última
  atualização do cadastro, que acompanha a expansão mas não é a mesma coisa.
- kW por mil habitantes pesa a favor de municípios pequenos: uma única minigeração rural muda o número de
  uma cidade de 3 mil habitantes.
- Os contornos do IBGE estão na qualidade mínima, para o mapa ficar leve. Boa Esperança do Norte (MT)
  ainda não tem contorno na API e fica fora do mapa.

## Licença

Código sob [MIT](LICENSE). Os dados seguem as licenças das fontes listadas acima.
