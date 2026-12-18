from datetime import date

import pytest
from conftest import ANO

from datalake import http, pipeline
from datalake.config import Config
from datalake.sources import ons, open_meteo


def test_catalogo_do_ons_filtra_parquet_por_ano(api):
    arquivos = ons.arquivos_anuais("carga-energia", ano_inicio=ANO)
    assert arquivos == {ANO: f"https://ons.teste/carga_diaria_{ANO}.parquet"}


def test_download_que_nao_e_parquet_falha(monkeypatch):
    monkeypatch.setattr(http, "get_bytes", lambda url: b"<html>erro</html>")
    with pytest.raises(ValueError, match="Parquet"):
        ons.baixar_parquet("https://ons.teste/x_2026.parquet")


def test_open_meteo_com_um_local_vira_lista(monkeypatch):
    monkeypatch.setattr(http, "get_json", lambda url, params: {"daily": {"time": []}})
    respostas = open_meteo.clima_diario(
        [{"latitude": -27.6, "longitude": -48.5}], date(2026, 1, 1), date(2026, 1, 2)
    )
    assert respostas == [{"daily": {"time": []}}]


def test_blocos_anuais():
    assert pipeline._blocos_anuais(date(2024, 11, 1), date(2026, 2, 3)) == [
        (date(2024, 11, 1), date(2024, 12, 31)),
        (date(2025, 1, 1), date(2025, 12, 31)),
        (date(2026, 1, 1), date(2026, 2, 3)),
    ]
    assert pipeline._blocos_anuais(date(2026, 1, 5), date(2026, 1, 4)) == []


def test_config_le_variaveis_de_ambiente(monkeypatch):
    monkeypatch.setenv("LAKE_URI", "s3://lake/")
    monkeypatch.setenv("S3_ENDPOINT", "rustfs:9000")
    monkeypatch.setenv("S3_ACCESS_KEY", "chave")
    monkeypatch.setenv("S3_SECRET_KEY", "segredo")
    monkeypatch.setenv("ANO_INICIO", "2023")
    cfg = Config.from_env()
    assert cfg.usa_s3 and cfg.lake_uri == "s3://lake"
    assert cfg.ano_inicio == 2023
    cfg.validar()


@pytest.mark.parametrize(
    "cfg, mensagem",
    [
        (Config(lake_uri="s3://lake"), "S3_ACCESS_KEY"),
        (Config(ano_inicio=1999), "ANO_INICIO"),
    ],
)
def test_config_invalida(cfg, mensagem):
    with pytest.raises(ValueError, match=mensagem):
        cfg.validar()
