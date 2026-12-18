"""Acesso ao lake.

- Escrita de arquivos brutos (bronze) com o sistema de arquivos do pyarrow,
  que fala S3 (RustFS, MinIO, AWS) e disco local com a mesma interface.
- Leitura e escrita de tabelas (silver e gold) com DuckDB, direto no S3.
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

import duckdb
from pyarrow import fs as pafs

from .config import Config

CAMADAS = ("bronze", "silver", "gold")


def carimbo_ingestao() -> str:
    """Identificador ordenável da ingestão, usado como partição no bronze."""
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S")


def sql_str(valor: str) -> str:
    return "'" + str(valor).replace("'", "''") + "'"


class Lake:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        if cfg.usa_s3:
            caminho = cfg.lake_uri.removeprefix("s3://")
            self.bucket = caminho.split("/")[0]
            self._raiz_fs = caminho
            self.raiz = cfg.lake_uri
            self.fs = pafs.S3FileSystem(
                access_key=cfg.s3_access_key,
                secret_key=cfg.s3_secret_key,
                region=cfg.s3_region,
                endpoint_override=cfg.s3_endpoint,
                scheme="https" if cfg.s3_use_ssl else "http",
                allow_bucket_creation=True,
            )
        else:
            base = Path(cfg.lake_uri).resolve().as_posix()
            self.bucket = None
            self._raiz_fs = base
            self.raiz = base
            self.fs = pafs.LocalFileSystem()

    # ------------------------------------------------------------------ caminhos
    def uri(self, *partes: str) -> str:
        """Caminho completo para o DuckDB (s3://... ou /caminho/local)."""
        return "/".join([self.raiz, *partes])

    def _fs(self, *partes: str) -> str:
        return "/".join([self._raiz_fs, *partes])

    # ------------------------------------------------------------------ arquivos
    def preparar(self) -> None:
        """Cria o bucket (S3) ou o diretório raiz (local) se ainda não existirem."""
        if self.bucket:
            info = self.fs.get_file_info(self.bucket)
            if info.type == pafs.FileType.NotFound:
                self.fs.create_dir(self.bucket)
        else:
            self.fs.create_dir(self._raiz_fs, recursive=True)

    def escrever_jsonl(self, caminho: str, registros: Iterable[dict]) -> str:
        """Grava registros como JSON por linha comprimido (gzip). Retorna o URI."""
        linhas = "\n".join(json.dumps(r, ensure_ascii=False) for r in registros)
        return self.escrever_bytes(caminho, gzip.compress(linhas.encode("utf-8")))

    def escrever_bytes(self, caminho: str, conteudo: bytes) -> str:
        destino = self._fs(caminho)
        if not self.bucket:
            self.fs.create_dir(destino.rsplit("/", 1)[0], recursive=True)
        with self.fs.open_output_stream(destino, compression=None) as saida:
            saida.write(conteudo)
        return self.uri(caminho)

    def escrever_json(self, caminho: str, objeto) -> str:
        texto = json.dumps(objeto, ensure_ascii=False, indent=2, sort_keys=True)
        return self.escrever_bytes(caminho, texto.encode("utf-8"))

    def ler_json(self, caminho: str):
        """Lê um JSON do lake; devolve None se o arquivo não existir."""
        if not self.existe(caminho):
            return None
        with self.fs.open_input_stream(self._fs(caminho), compression=None) as entrada:
            return json.loads(entrada.read().decode("utf-8"))

    def existe(self, caminho: str) -> bool:
        return self.fs.get_file_info(self._fs(caminho)).type == pafs.FileType.File

    def tem_arquivos(self, prefixo: str) -> bool:
        seletor = pafs.FileSelector(self._fs(prefixo), recursive=True, allow_not_found=True)
        return any(i.type == pafs.FileType.File for i in self.fs.get_file_info(seletor))

    def limpar(self, prefixo: str) -> None:
        self.fs.delete_dir_contents(self._fs(prefixo), missing_dir_ok=True)

    def garantir_dir(self, prefixo: str) -> None:
        if not self.bucket:
            self.fs.create_dir(self._fs(prefixo), recursive=True)

    # ------------------------------------------------------------------ DuckDB
    def conectar(self, espacial: bool = False) -> duckdb.DuckDBPyConnection:
        """Conexão DuckDB com acesso ao lake. `espacial` carrega as funções ST_* (contornos)."""
        con = duckdb.connect()
        if espacial:
            con.execute("INSTALL spatial")
            con.execute("LOAD spatial")
            # Coordenadas sempre em (longitude, latitude), como no GeoJSON.
            con.execute("SET geometry_always_xy = true")
        if self.bucket:
            con.execute("INSTALL httpfs")
            con.execute("LOAD httpfs")
            con.execute(
                f"""
                CREATE OR REPLACE SECRET lake (
                    TYPE s3,
                    KEY_ID {sql_str(self.cfg.s3_access_key)},
                    SECRET {sql_str(self.cfg.s3_secret_key)},
                    REGION {sql_str(self.cfg.s3_region)},
                    ENDPOINT {sql_str(self.cfg.s3_endpoint or "s3.amazonaws.com")},
                    URL_STYLE 'path',
                    USE_SSL {str(self.cfg.s3_use_ssl).lower()},
                    SCOPE {sql_str(self.raiz)}
                )
                """
            )
        return con

    def ler_tabela(self, camada: str, tabela: str) -> str:
        """Expressão SQL que lê uma tabela parquet do lake."""
        glob = self.uri(camada, tabela, "**", "*.parquet")
        return f"read_parquet({sql_str(glob)}, hive_partitioning = true)"

    def registrar_views(self, con: duckdb.DuckDBPyConnection, camada: str, tabelas: Iterable[str]):
        for tabela in tabelas:
            origem = self.ler_tabela(camada, tabela)
            con.execute(f"CREATE OR REPLACE VIEW {tabela} AS SELECT * FROM {origem}")

    def gravar_tabela(
        self,
        con: duckdb.DuckDBPyConnection,
        consulta: str,
        camada: str,
        tabela: str,
        particoes: tuple[str, ...] = (),
    ) -> int:
        """Substitui a tabela inteira pelo resultado da consulta. Retorna o número de linhas."""
        # Materializa antes de apagar a versão anterior: a janela sem dados fica mínima.
        con.execute(f"CREATE OR REPLACE TEMP TABLE _saida AS {consulta}")
        linhas = con.execute("SELECT count(*) FROM _saida").fetchone()[0]
        self.limpar(f"{camada}/{tabela}")
        self.garantir_dir(f"{camada}/{tabela}")
        if particoes:
            destino = sql_str(self.uri(camada, tabela))
            opcoes = (
                f"FORMAT parquet, COMPRESSION zstd, PARTITION_BY ({', '.join(particoes)}), "
                "FILENAME_PATTERN 'parte_{i}', OVERWRITE_OR_IGNORE true"
            )
        else:
            destino = sql_str(self.uri(camada, tabela, "parte_0.parquet"))
            opcoes = "FORMAT parquet, COMPRESSION zstd"
        con.execute(f"COPY _saida TO {destino} ({opcoes})")
        con.execute("DROP TABLE _saida")
        return linhas
