"""Dispara a DAG pela API REST do Airflow e espera o fim (teste ponta a ponta do CI).

    python3 scripts/e2e_airflow.py

Só usa a biblioteca padrão: roda direto no runner, fora dos contêineres.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ.get("AIRFLOW_URL", "http://localhost:8080")
DAG = "datalake_energia_clima"
USUARIO = os.environ.get("AIRFLOW_USER", "airflow")
SENHA = os.environ.get("AIRFLOW_PASSWORD", "airflow")


def chamar(metodo: str, caminho: str, corpo=None, token: str | None = None):
    cabecalhos = {"Content-Type": "application/json"}
    if token:
        cabecalhos["Authorization"] = f"Bearer {token}"
    dados = json.dumps(corpo).encode() if corpo is not None else None
    pedido = urllib.request.Request(BASE + caminho, data=dados, method=metodo, headers=cabecalhos)
    try:
        with urllib.request.urlopen(pedido, timeout=30) as resposta:
            texto = resposta.read().decode()
    except urllib.error.HTTPError as erro:
        detalhe = erro.read().decode(errors="replace")[:500]
        raise RuntimeError(f"{metodo} {caminho} -> HTTP {erro.code}: {detalhe}") from erro
    return json.loads(texto) if texto else None


def esperar(descricao: str, verificar, limite_s: int, intervalo_s: int = 10):
    prazo = time.monotonic() + limite_s
    ultimo_erro = None
    while time.monotonic() < prazo:
        try:
            resultado = verificar()
            if resultado:
                return resultado
        except (OSError, RuntimeError) as erro:
            ultimo_erro = erro
        time.sleep(intervalo_s)
    sys.exit(f"Tempo esgotado esperando {descricao}. Último erro: {ultimo_erro}")


def main() -> None:
    esperar("a API do Airflow", lambda: chamar("GET", "/api/v2/monitor/health"), 900)
    token = chamar("POST", "/auth/token", {"username": USUARIO, "password": SENHA})["access_token"]
    esperar("a DAG ser lida", lambda: chamar("GET", f"/api/v2/dags/{DAG}", token=token), 300)
    chamar("PATCH", f"/api/v2/dags/{DAG}", {"is_paused": False}, token)

    execucao = chamar("POST", f"/api/v2/dags/{DAG}/dagRuns", {"logical_date": None}, token)
    run_id = urllib.parse.quote(execucao["dag_run_id"], safe="")
    print("Execução disparada:", execucao["dag_run_id"], flush=True)

    def terminou():
        estado = chamar("GET", f"/api/v2/dags/{DAG}/dagRuns/{run_id}", token=token)["state"]
        print(time.strftime("%H:%M:%S"), estado, flush=True)
        return estado if estado in ("success", "failed") else None

    estado = esperar("a execução terminar", terminou, 1800, 20)
    tarefas = chamar("GET", f"/api/v2/dags/{DAG}/dagRuns/{run_id}/taskInstances", token=token)
    for tarefa in sorted(tarefas["task_instances"], key=lambda t: t.get("start_date") or ""):
        indice = tarefa.get("map_index", -1)
        nome = tarefa["task_id"] + (f"[{indice}]" if indice >= 0 else "")
        print(f"  {nome}: {tarefa['state']}")
    if estado != "success":
        sys.exit("A DAG terminou com falha")


if __name__ == "__main__":
    main()
