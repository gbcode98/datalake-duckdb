"""Open-Meteo: série histórica diária de clima (reanálise ERA5), sem chave de API."""

from __future__ import annotations

from datetime import date

from .. import http
from ..config import VARIAVEIS_CLIMA

ARQUIVO = "https://archive-api.open-meteo.com/v1/archive"


def clima_diario(locais: list[dict], inicio: date, fim: date) -> list[dict]:
    """Uma resposta por local, na mesma ordem de `locais` (cada um com latitude e longitude)."""
    resposta = http.get_json(
        ARQUIVO,
        {
            "latitude": ",".join(f"{local['latitude']:.4f}" for local in locais),
            "longitude": ",".join(f"{local['longitude']:.4f}" for local in locais),
            "start_date": inicio.isoformat(),
            "end_date": fim.isoformat(),
            "daily": ",".join(VARIAVEIS_CLIMA),
            "timezone": "America/Sao_Paulo",
        },
    )
    # Com um único local a API devolve um objeto, não uma lista.
    respostas = resposta if isinstance(resposta, list) else [resposta]
    if len(respostas) != len(locais):
        raise ValueError(f"Open-Meteo devolveu {len(respostas)} séries para {len(locais)} locais")
    return respostas
