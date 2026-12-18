"""ANEEL: dados abertos da Agência Nacional de Energia Elétrica.

O portal é um CKAN, como o do ONS. Cada conjunto tem um arquivo principal,
substituído pela ANEEL quando os dados mudam (a geração distribuída muda todo dia).
"""

from __future__ import annotations

from pathlib import Path

from .. import http

CATALOGO = "https://dadosabertos.aneel.gov.br/api/3/action/package_show"


def url_do_arquivo(pacote: str, arquivo: str) -> str:
    """URL do recurso do pacote cujo nome de arquivo é `arquivo`."""
    resposta = http.get_json(CATALOGO, {"id": pacote})
    for recurso in resposta["result"]["resources"]:
        url = recurso.get("url") or ""
        if url.rsplit("/", 1)[-1] == arquivo:
            return url
    raise LookupError(f"Arquivo {arquivo} não encontrado no pacote {pacote} da ANEEL")


def versao(url: str) -> str:
    """Identificador da versão do arquivo remoto (ETag ou data de modificação)."""
    cabecalhos = http.head(url)
    return (cabecalhos.get("etag") or cabecalhos.get("last-modified") or "").strip('"')


def baixar(url: str, destino: Path) -> int:
    return http.baixar_arquivo(url, destino)
