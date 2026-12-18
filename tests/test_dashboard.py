"""O painel abre sem erro sobre um lake gerado com as APIs falsas."""

from pathlib import Path

import pytest
from test_pipeline import rodar

testing = pytest.importorskip("streamlit.testing.v1", reason="instale o extra [dashboard]")
import streamlit as st  # noqa: E402

PAINEL = str(Path(__file__).parents[1] / "app" / "dashboard.py")


@pytest.fixture(autouse=True)
def _sem_cache():
    st.cache_data.clear()
    st.cache_resource.clear()


@pytest.mark.parametrize("tema", ["escuro", "claro"])
def test_painel_abre_em_todos_os_recortes(api, cfg, monkeypatch, tema):
    rodar(cfg)
    monkeypatch.setenv("LAKE_URI", cfg.lake_uri)
    app = testing.AppTest.from_file(PAINEL, default_timeout=60)
    app.session_state["tema"] = tema
    app.run()
    assert not app.exception
    assert len(app.tabs) == 5
    for recorte in ("SIN", "N", "NE", "S", "SE"):
        app.selectbox[0].set_value(recorte).run()
        assert not app.exception, recorte


def test_painel_sem_gold_explica_o_que_fazer(tmp_path, monkeypatch):
    monkeypatch.setenv("LAKE_URI", (tmp_path / "lake").as_posix())
    app = testing.AppTest.from_file(PAINEL, default_timeout=60)
    app.run()
    assert not app.exception
    assert "camada gold" in app.info[0].value
