"""Cliente HTTP com novas tentativas para as APIs públicas."""

from __future__ import annotations

import logging
import threading
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)

TIMEOUT = (10, 120)  # conexão, leitura (segundos)
USER_AGENT = "datalake-duckdb/1.0 (+https://github.com/gbcode98/datalake-duckdb)"

_local = threading.local()


def _sessao() -> requests.Session:
    # Uma sessão por thread: requests.Session não é garantidamente thread-safe.
    sessao = getattr(_local, "sessao", None)
    if sessao is None:
        tentativas = Retry(
            total=6,
            backoff_factor=2,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET", "HEAD"),
            respect_retry_after_header=True,
        )
        sessao = requests.Session()
        sessao.headers["User-Agent"] = USER_AGENT
        sessao.mount("https://", HTTPAdapter(max_retries=tentativas))
        _local.sessao = sessao
    return sessao


def get_json(url: str, params: dict[str, Any] | None = None) -> Any:
    resposta = _sessao().get(url, params=params, timeout=TIMEOUT)
    resposta.raise_for_status()
    return resposta.json()


def get_bytes(url: str) -> bytes:
    resposta = _sessao().get(url, timeout=TIMEOUT)
    resposta.raise_for_status()
    return resposta.content


def head(url: str) -> dict[str, str]:
    """Cabeçalhos de um arquivo remoto, para saber se ele mudou sem baixá-lo."""
    resposta = _sessao().head(url, timeout=TIMEOUT, allow_redirects=True)
    resposta.raise_for_status()
    return {k.lower(): v for k, v in resposta.headers.items()}
