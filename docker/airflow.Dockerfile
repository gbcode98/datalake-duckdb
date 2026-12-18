FROM apache/airflow:3.4.1-python3.12

# Instala o pacote do projeto fixando a versão do Airflow da imagem,
# para o pip não trocar dependências do próprio Airflow.
COPY --chown=airflow:0 pyproject.toml README.md /opt/datalake/
COPY --chown=airflow:0 src /opt/datalake/src
RUN pip install --no-cache-dir "apache-airflow==${AIRFLOW_VERSION}" /opt/datalake

# Extensão do DuckDB para S3 já na imagem: as tarefas não dependem de baixá-la.
RUN python -c "import duckdb; duckdb.execute('INSTALL httpfs')"
