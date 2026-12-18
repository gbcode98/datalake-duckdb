"""APIs falsas para os testes: o pipeline roda inteiro, sem internet."""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pytest

from datalake import http
from datalake.config import CAPITAIS, DATASETS_ANEEL, DATASETS_ONS, VARIAVEIS_CLIMA, Config

ANO = 2026
DIAS = 10
SUBSISTEMAS = ("N", "NE", "S", "SE")
# Carga diária de cada subsistema no dia d: base + 10 * d (MW médios).
CARGA_BASE = {"N": 8000.0, "NE": 13000.0, "S": 14000.0, "SE": 45000.0}


def populacao(uf_indice: int) -> int:
    return 1_000_000 * (uf_indice + 1)


def temperatura(uf_indice: int) -> float:
    return 15.0 + uf_indice / 2


# ------------------------------------------------------------------ território
# Cada UF é um quadrado de 1,5° numa faixa de latitude; a metade oeste é a capital e a
# leste, um município do interior (na primeira UF, um MultiPolygon com uma fresta).
LAT_SUL, LAT_NORTE = -20.0, -18.5
# Geração distribuída de cada capital e de cada município do interior (kW).
GD_KW_CAPITAL = 10 * 5.0 + 2 * 50.0
GD_KW_INTERIOR = 3 * 10.0 + 100.0


def oeste(i: int) -> float:
    return -73.0 + 1.6 * i


def cod_interior(uf: str) -> int:
    return CAPITAIS[uf][0] // 100000 * 100000 + 99999


def populacao_municipio(i: int, capital: bool) -> int:
    return 200_000 * (i + 1) if capital else 50_000


def _retangulo(lon0: float, lon1: float, lat0: float, lat1: float) -> list:
    return [[[lon0, lat0], [lon1, lat0], [lon1, lat1], [lon0, lat1], [lon0, lat0]]]


def _malha(divisao: str) -> dict:
    feicoes = []
    for i, (uf, (cod, _)) in enumerate(CAPITAIS.items()):
        x0, meio, x1 = oeste(i), oeste(i) + 0.75, oeste(i) + 1.5
        if divisao == "UF":
            geo = {"type": "Polygon", "coordinates": _retangulo(x0, x1, LAT_SUL, LAT_NORTE)}
            feicoes.append({"properties": {"codarea": str(cod // 100000)}, "geometry": geo})
            continue
        capital = {"type": "Polygon", "coordinates": _retangulo(x0, meio, LAT_SUL, LAT_NORTE)}
        if i == 0:
            interior = {
                "type": "MultiPolygon",
                "coordinates": [  # duas partes separadas, como um município com ilha
                    _retangulo(meio, x1, LAT_SUL, -19.26),
                    _retangulo(meio, x1, -19.24, LAT_NORTE),
                ],
            }
        else:
            interior = {"type": "Polygon", "coordinates": _retangulo(meio, x1, LAT_SUL, LAT_NORTE)}
        feicoes.append({"properties": {"codarea": str(cod)}, "geometry": capital})
        feicoes.append({"properties": {"codarea": str(cod_interior(uf))}, "geometry": interior})
    return {"type": "FeatureCollection", "features": feicoes}


def _municipios() -> list[dict]:
    linhas = []
    for uf, (cod, _) in CAPITAIS.items():
        for codigo, nome in ((cod, f"Cidade {uf}"), (cod_interior(uf), f"Interior {uf}")):
            linhas.append(
                {
                    "municipio-id": codigo,
                    "municipio-nome": nome,
                    "UF-id": cod // 100000,
                    "UF-sigla": uf,
                    "regiao-nome": "Região",
                }
            )
    return linhas


def _geracao_distribuida(tmp: Path) -> Path:
    """Uma linha por instalação, com CPF e nome do titular, como no arquivo da ANEEL."""
    linhas = []
    for uf, (cod, _) in CAPITAIS.items():
        instalacoes = (
            [(cod, "UFV", "Radiação solar", "Microgeracao", "Residencial", 5.0, "2024-03-01")] * 10
            + [(cod, "UFV", "Radiação solar", "Microgeracao", "Comercial", 50.0, "2025-06-01")] * 2
            + [
                (
                    cod_interior(uf),
                    "UFV",
                    "Radiação solar",
                    "Microgeracao",
                    "Rural",
                    10.0,
                    "2023-01-10",
                )
            ]
            * 3
            # 1900 é o "sem data" do cadastro da ANEEL.
            + [
                (
                    cod_interior(uf),
                    "UTE",
                    "Biogás - RA",
                    "Minigeracao",
                    "Rural",
                    100.0,
                    "1900-01-01",
                )
            ]
        )
        linhas += [(uf, *linha) for linha in instalacoes]
    destino = tmp / "geracao_distribuida.parquet"
    con = duckdb.connect()
    con.execute(
        """CREATE TABLE gd (SigUF VARCHAR, CodMunicipioIbge BIGINT, SigTipoGeracao VARCHAR,
           DscFonteGeracao VARCHAR, DscPorte VARCHAR, DscClasseConsumo VARCHAR,
           MdaPotenciaInstaladaKW DOUBLE, DthAtualizaCadastralEmpreend DATE)"""
    )
    con.executemany("INSERT INTO gd VALUES (?, ?, ?, ?, ?, ?, ?, ?)", linhas)
    con.execute(
        f"""COPY (
            SELECT DATE '{ANO}-01-11' AS DatGeracaoConjuntoDados, *, 1 AS QtdUCRecebeCredito,
                   '123.456.789-00' AS NumCPFCNPJ, 'Fulano de Tal' AS NomTitularEmpreendimento,
                   '88000-000' AS CodCEP
            FROM gd
        ) TO '{destino.as_posix()}' (FORMAT parquet)"""
    )
    return destino


SIGA_COLUNAS = (
    "DatGeracaoConjuntoDados;NomEmpreendimento;CodCEG;SigUFPrincipal;SigTipoGeracao;"
    "DscFaseUsina;DscOrigemCombustivel;DscFonteCombustivel;DatEntradaOperacao;"
    "MdaPotenciaOutorgadaKw;MdaPotenciaFiscalizadaKw;NumCoordNEmpreendimento;"
    "NumCoordEEmpreendimento;DatInicioVigencia;DscMuninicpios"
)


def _usinas(tmp: Path) -> Path:
    """CSV do SIGA com as manias reais: vírgula decimal, coordenada 0 e CEG repetido."""

    def coord(valor: float) -> str:
        return f"{valor:.8f}".replace(".", ",")

    ufs = list(CAPITAIS)
    linhas = [
        # Hidrelétrica na capital da 1ª UF, em operação (duas vigências: fica a mais nova).
        f"{ANO}-01-01;Usina Rio Azul;UHE.PH.{ufs[0]}.000001-0.1;{ufs[0]};UHE;Operação;Hídrica;"
        f"Potencial hidráulico;2015-05-01;100000,00;98000;{coord(-19.2)};{coord(oeste(0) + 0.3)};"
        f"2020-01-01;Cidade {ufs[0]} - {ufs[0]}",
        f"{ANO}-01-01;Usina Rio Azul;UHE.PH.{ufs[0]}.000001-0.1;{ufs[0]};UHE;Operação;Hídrica;"
        f"Potencial hidráulico;2015-05-01;90000,00;90000;{coord(-19.2)};{coord(oeste(0) + 0.3)};"
        f"2010-01-01;Cidade {ufs[0]} - {ufs[0]}",
        # Eólica em construção no interior da 2ª UF: vale a potência outorgada.
        f"{ANO}-01-01;Parque Vento Forte;EOL.CV.{ufs[1]}.000002-0.1;{ufs[1]};EOL;Construção;"
        f"Eólica;Cinética do vento;;50000,00;0;{coord(-19.0)};{coord(oeste(1) + 1.1)};"
        f"2024-01-01;Interior {ufs[1]} - {ufs[1]}",
        # Microusina de pessoa física: não pode entrar no lake.
        f"{ANO}-01-01;Maria da Silva;UFV.RS.{ufs[2]}.000003-0.1;{ufs[2]};UFV;Operação;Solar;"
        f"Radiação solar;2021-02-23;1,00;1;{coord(-19.5)};{coord(oeste(2) + 0.2)};2021-01-01;"
        f"Cidade {ufs[2]} - {ufs[2]}",
        # Térmica sem coordenada: fica no primeiro município citado.
        f"{ANO}-01-01;Termo Sem Coordenada;UTE.FL.{ufs[3]}.000004-0.1;{ufs[3]};UTE;Operação;"
        f"Fóssil;Petróleo;2004-07-08;20000,00;20000;0,00000000;0,00000000;2004-01-01;"
        f"Interior {ufs[3]} - {ufs[3]}, Cidade {ufs[3]} - {ufs[3]}",
        # Térmica no mar, fora dos contornos: o cadastro diz o município.
        f"{ANO}-01-01;Termo do Porto;UTE.FL.{ufs[4]}.000005-0.1;{ufs[4]};UTE;Operação;Fóssil;"
        f"Gás natural;2010-01-01;30000,00;30000;{coord(-21.5)};{coord(oeste(4) + 0.5)};"
        f"2010-01-01;Cidade {ufs[4]} - {ufs[4]}",
    ]
    destino = tmp / "siga.csv"
    texto = "\r\n".join([SIGA_COLUNAS, *linhas]) + "\r\n"
    destino.write_text(texto, encoding="utf-8", newline="")  # CRLF como no arquivo real
    return destino


def _parquet(tmp: Path, nome: str, sql: str) -> bytes:
    destino = tmp / nome
    duckdb.execute(f"COPY ({sql}) TO '{destino.as_posix()}' (FORMAT parquet)")
    return destino.read_bytes()


def _arquivos_ons(tmp: Path) -> dict[str, bytes]:
    # Imita as manias reais do ONS: código do subsistema com espaços, números
    # como texto no balanço, data como texto na EAR e linhas do SIN no balanço.
    dias = f"range(DATE '{ANO}-01-01', DATE '{ANO}-01-01' + INTERVAL {DIAS} DAY, INTERVAL 1 DAY)"
    base = "MAP {" + ", ".join(f"'{s}': {v}" for s, v in CARGA_BASE.items()) + "}"
    subs = "['N', 'NE', 'S', 'SE']"
    carga = f"""
        SELECT rpad(s, 3, ' ') AS id_subsistema, s AS nom_subsistema,
               d::TIMESTAMP AS din_instante,
               {base}[s] + 10 * date_diff('day', DATE '{ANO}-01-01', d::DATE)
                   AS val_cargaenergiamwmed
        FROM unnest({subs}) AS t(s), unnest({dias}) AS u(d)
    """
    horas = (
        f"range(TIMESTAMP '{ANO}-01-01', TIMESTAMP '{ANO}-01-01' + INTERVAL {DIAS} DAY, "
        "INTERVAL 1 HOUR)"
    )
    balanco = f"""
        WITH h AS (
            SELECT s, i,
                   {base}[s] + 10 * date_diff('day', DATE '{ANO}-01-01', i::DATE) AS carga
            FROM unnest({subs}) AS t(s), unnest({horas}) AS u(i)
        )
        SELECT rpad(s, 3, ' ') AS id_subsistema, s AS nom_subsistema, i AS din_instante,
               (carga * 0.6)::VARCHAR AS val_gerhidraulica,
               (carga * 0.1)::VARCHAR AS val_gertermica,
               (carga * 0.2)::VARCHAR AS val_gereolica,
               CASE WHEN hour(i) = 3 THEN '-1.5' ELSE (carga * 0.1)::VARCHAR END AS val_gersolar,
               carga::VARCHAR AS val_carga, '0'::VARCHAR AS val_intercambio
        FROM h
        UNION ALL
        SELECT 'SIN', 'SIN', i, '1', '1', '1', '1', '4', '0' FROM unnest({horas}) AS u(i)
    """
    ear = f"""
        SELECT s AS id_subsistema, s AS nom_subsistema, strftime(d, '%Y-%m-%d') AS ear_data,
               1000.0 AS ear_max_subsistema, 600.0 AS ear_verif_subsistema_mwmes,
               60.0 AS ear_verif_subsistema_percentual
        FROM unnest({subs}) AS t(s), unnest({dias}) AS u(d)
    """
    return {
        "carga_diaria": _parquet(tmp, "carga.parquet", carga),
        "geracao_horaria": _parquet(tmp, "balanco.parquet", balanco),
        "reservatorios_diario": _parquet(tmp, "ear.parquet", ear),
    }


class APIFalsa:
    """Responde como IBGE, ONS e Open-Meteo, e conta as chamadas."""

    def __init__(self, tmp: Path):
        self.parquets = _arquivos_ons(tmp)
        self.aneel = {
            DATASETS_ANEEL["geracao_distribuida"][1]: _geracao_distribuida(tmp),
            DATASETS_ANEEL["usinas"][1]: _usinas(tmp),
        }
        self.chamadas: list[str] = []
        self.etag = "v1"
        self.ufs = list(CAPITAIS)

    # ------------------------------------------------------------------ JSON
    def get_json(self, url: str, params: dict | None = None):
        self.chamadas.append(url)
        params = params or {}
        if url.endswith("/localidades/estados"):
            return [
                {
                    "id": cod // 100000,
                    "sigla": uf,
                    "nome": f"Estado {uf}",
                    "regiao": {"id": 1, "sigla": "R", "nome": "Região"},
                }
                for uf, (cod, _) in CAPITAIS.items()
            ]
        if url.endswith("/localidades/municipios"):
            return _municipios()
        if "/malhas/paises/BR" in url:
            return _malha(params["intrarregiao"])
        if "apisidra" in url and "/n6/" in url:
            cabecalho = {"NC": "Nível", "D1C": "Município", "D3N": "Ano", "V": "Valor"}
            linhas = [cabecalho]
            for i, (uf, (cod, _)) in enumerate(CAPITAIS.items()):
                for codigo, capital in ((cod, True), (cod_interior(uf), False)):
                    valor = str(populacao_municipio(i, capital))
                    linhas.append({"NC": "6", "D1C": str(codigo), "D3N": str(ANO), "V": valor})
            return linhas
        if "dadosabertos.aneel.gov.br" in url:
            pacote = params["id"]
            arquivo = next(a for p, a in DATASETS_ANEEL.values() if p == pacote)
            return {
                "result": {
                    "resources": [
                        {"url": f"https://aneel.teste/{pacote}/dicionario.pdf"},
                        {"url": f"https://aneel.teste/{pacote}/{arquivo}"},
                    ]
                }
            }
        if "/localidades/municipios/" in url:
            codigos = url.rsplit("/", 1)[1].split("|")
            return [{"id": int(c), "nome": f"Capital {c}"} for c in codigos]
        if "/malhas/municipios/" in url:
            codigo = re.search(r"municipios/(\d+)/", url).group(1)
            return [{"id": codigo, "centroide": {"latitude": -20.0, "longitude": -45.0}}]
        if "apisidra" in url:
            cabecalho = {"NC": "Nível", "D1C": "UF", "D3N": "Ano", "V": "Valor"}
            return [cabecalho] + [
                {"NC": "3", "D1C": str(cod // 100000), "D3N": str(ANO - 1), "V": str(populacao(i))}
                for i, (cod, _) in enumerate(CAPITAIS.values())
            ]
        if "dados.ons.org.br" in url:
            pacote = params["id"]
            nome = next(n for n, p in DATASETS_ONS.items() if p == pacote)
            return {
                "result": {
                    "resources": [
                        {"format": "CSV", "url": f"https://ons.teste/{nome}_{ANO}.csv"},
                        {"format": "PARQUET", "url": f"https://ons.teste/{nome}_2015.parquet"},
                        {"format": "PARQUET", "url": f"https://ons.teste/{nome}_{ANO}.parquet"},
                    ]
                }
            }
        if "open-meteo" in url:
            return self._clima(params)
        raise AssertionError(f"URL inesperada nos testes: {url}")

    def _clima(self, params: dict) -> list[dict]:
        inicio = date.fromisoformat(params["start_date"])
        fim = date.fromisoformat(params["end_date"])
        dias = [(inicio + timedelta(d)).isoformat() for d in range((fim - inicio).days + 1)]
        respostas = []
        for i, _ in enumerate(params["latitude"].split(",")):
            temp = temperatura(i)
            diario = {"time": dias}
            for variavel in VARIAVEIS_CLIMA:
                diario[variavel] = [temp] * len(dias)
            diario["temperature_2m_max"] = [temp + 5] * len(dias)
            diario["temperature_2m_min"] = [temp - 5] * len(dias)
            respostas.append({"latitude": 0, "longitude": 0, "daily": diario})
        return respostas

    # --------------------------------------------------------------- arquivos
    def head(self, url: str) -> dict:
        self.chamadas.append(f"HEAD {url}")
        return {"etag": f'"{self.etag}"'}

    def baixar_arquivo(self, url: str, destino: Path) -> int:
        self.chamadas.append(f"GET {url}")
        conteudo = self.aneel[url.rsplit("/", 1)[1]].read_bytes()
        destino.write_bytes(conteudo)
        return len(conteudo)

    def get_bytes(self, url: str) -> bytes:
        self.chamadas.append(f"GET {url}")
        nome = re.search(r"ons\.teste/(\w+?)_\d{4}\.parquet", url).group(1)
        return self.parquets[nome]


@pytest.fixture
def api(tmp_path, monkeypatch) -> APIFalsa:
    falsa = APIFalsa(tmp_path)
    monkeypatch.setattr(http, "get_json", falsa.get_json)
    monkeypatch.setattr(http, "get_bytes", falsa.get_bytes)
    monkeypatch.setattr(http, "head", falsa.head)
    monkeypatch.setattr(http, "baixar_arquivo", falsa.baixar_arquivo)
    return falsa


@pytest.fixture
def cfg(tmp_path) -> Config:
    return Config(lake_uri=(tmp_path / "lake").as_posix(), ano_inicio=ANO, clima_pausa_s=0)
