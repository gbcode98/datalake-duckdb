"""APIs falsas para os testes: o pipeline roda inteiro, sem internet."""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pytest

from datalake import http
from datalake.config import CAPITAIS, DATASETS_ONS, VARIAVEIS_CLIMA, Config

ANO = 2026
DIAS = 10
SUBSISTEMAS = ("N", "NE", "S", "SE")
# Carga diária de cada subsistema no dia d: base + 10 * d (MW médios).
CARGA_BASE = {"N": 8000.0, "NE": 13000.0, "S": 14000.0, "SE": 45000.0}


def populacao(uf_indice: int) -> int:
    return 1_000_000 * (uf_indice + 1)


def temperatura(uf_indice: int) -> float:
    return 15.0 + uf_indice / 2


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
    return falsa


@pytest.fixture
def cfg(tmp_path) -> Config:
    return Config(lake_uri=(tmp_path / "lake").as_posix(), ano_inicio=ANO, clima_pausa_s=0)
