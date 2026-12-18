"""ONS: dados abertos do Operador Nacional do Sistema Elétrico.

O catálogo (CKAN) lista um arquivo Parquet por ano em cada conjunto de dados.
Os arquivos ficam num bucket S3 público e o do ano corrente é atualizado todo dia.
"""

from __future__ import annotations

import re

from .. import http

CATALOGO = "https://dados.ons.org.br/api/3/action/package_show"
_ANO_NO_NOME = re.compile(r"_(\d{4})\.parquet$", re.IGNORECASE)


def arquivos_anuais(pacote: str, ano_inicio: int) -> dict[int, str]:
    """URLs dos arquivos Parquet do pacote, por ano, a partir de ano_inicio."""
    resposta = http.get_json(CATALOGO, {"id": pacote})
    arquivos: dict[int, str] = {}
    for recurso in resposta["result"]["resources"]:
        url = recurso.get("url") or ""
        achou = _ANO_NO_NOME.search(url)
        if (recurso.get("format") or "").upper() != "PARQUET" or not achou:
            continue
        ano = int(achou.group(1))
        if ano >= ano_inicio:
            arquivos[ano] = url
    return dict(sorted(arquivos.items()))


def versao(url: str) -> str:
    """Identificador da versão do arquivo remoto (ETag do S3)."""
    cabecalhos = http.head(url)
    return (cabecalhos.get("etag") or cabecalhos.get("last-modified") or "").strip('"')


def baixar_parquet(url: str) -> bytes:
    conteudo = http.get_bytes(url)
    # Todo Parquet começa e termina com "PAR1": barra downloads truncados.
    if len(conteudo) < 8 or conteudo[:4] != b"PAR1" or conteudo[-4:] != b"PAR1":
        raise ValueError(f"Arquivo não parece Parquet válido: {url}")
    return conteudo
