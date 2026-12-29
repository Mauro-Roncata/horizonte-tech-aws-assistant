import io
import re
import boto3
import pandas as pd
import pyarrow.parquet as pq

BUCKET = "horizonte-tech-datalake-839937205416"
REGION = "us-east-1"
GLUE_DB = "horizonte_tech_db"

s3 = boto3.client("s3", region_name=REGION)
glue = boto3.client("glue", region_name=REGION)

# Contrato de dados esperado para a zona trusted
CONTRATO_DOCUMENTOS = {
    "doc_id": "string",
    "titulo": "string",
    "area_responsavel": "string",
    "vigencia_inicio": "date",
    "versao": "string",
    "status": "string",
    "arquivo": "string",
}

CONTRATO_CHUNKS = {
    "doc_id": "string",
    "secao": "string",
    "texto": "string",
    "status": "string",
}

DOMINIO_STATUS = {"vigente", "revogada"}


def ler_bytes_s3(chave: str) -> bytes:
    return s3.get_object(Bucket=BUCKET, Key=chave)["Body"].read()


def listar_chaves_s3(prefixo: str) -> list:
    chaves = []
    paginator = s3.get_paginator("list_objects_v2")
    for pagina in paginator.paginate(Bucket=BUCKET, Prefix=prefixo):
        for obj in pagina.get("Contents", []):
            if not obj["Key"].endswith("/"):
                chaves.append(obj["Key"])
    return chaves


def extrair_secoes_markdown(conteudo_md: str) -> list:
    padrao = re.compile(r"^##\s+(.+)$", re.MULTILINE)
    matches = list(padrao.finditer(conteudo_md))
    secoes = []
    for i, match in enumerate(matches):
        titulo = match.group(1).strip()
        inicio = match.end()
        fim = matches[i + 1].start() if i + 1 < len(matches) else len(conteudo_md)
        texto = conteudo_md[inicio:fim].strip()
        secoes.append((titulo, texto))
    return secoes


def carregar_trusted_documentos():
    chave = "trusted/documentos/documentos.parquet"
    dados = ler_bytes_s3(chave)
    schema_pq = pq.read_schema(io.BytesIO(dados))
    df = pd.read_parquet(io.BytesIO(dados), engine="pyarrow")
    return df, schema_pq


def carregar_trusted_chunks():
    chaves = [k for k in listar_chaves_s3("trusted/chunks/") if k.endswith(".parquet")]
    partes = []
    schemas_pq = {}
    for chave in sorted(chaves):
        match = re.search(r"status=([^/]+)/", chave)
        status_part = match.group(1) if match else None
        dados = ler_bytes_s3(chave)
        schemas_pq[chave] = pq.read_schema(io.BytesIO(dados))
        df_part = pd.read_parquet(io.BytesIO(dados), engine="pyarrow")
        df_part["status"] = status_part
        partes.append(df_part)
    df_chunks = pd.concat(partes, ignore_index=True)
    return df_chunks, schemas_pq


def obter_schema_glue(nome_tabela: str) -> dict:
    resp = glue.get_table(DatabaseName=GLUE_DB, Name=nome_tabela)["Table"]
    colunas = {}
    for col in resp["StorageDescriptor"]["Columns"]:
        colunas[col["Name"]] = col["Type"]
    for part in resp.get("PartitionKeys", []):
        colunas[part["Name"]] = part["Type"]
    return colunas


def checar_nulos_e_vazios(df: pd.DataFrame, nome: str) -> list:
    falhas = []
    print(f"\n[Verificacao 2 - Nulos e vazios] Tabela: {nome}")
    for col in df.columns:
        nulos = int(df[col].isna().sum())
        vazios = int(
            df[col].dropna().apply(lambda v: isinstance(v, str) and v.strip() == "").sum()
        )
        print(f"  - {col}: nulos={nulos}, vazios={vazios}")
        if nulos > 0 or vazios > 0:
            falhas.append(f"{nome}.{col} possui {nulos} nulos e {vazios} vazios")
    return falhas


def checar_schema(schema_glue: dict, contrato: dict, nome: str) -> list:
    falhas = []
    print(f"\n[Verificacao 4 - Schema Glue] Tabela: {nome}")
    for col, tipo_esperado in contrato.items():
        tipo_real = schema_glue.get(col)
        status = "OK" if tipo_real == tipo_esperado else "FALHA"
        print(f"  - {col}: esperado={tipo_esperado} | atual={tipo_real} -> {status}")
        if status == "FALHA":
            falhas.append(
                f"{nome}.{col}: tipo esperado '{tipo_esperado}', encontrado '{tipo_real}'"
            )
    extras = set(schema_glue.keys()) - set(contrato.keys())
    if extras:
        falhas.append(f"{nome}: colunas extras inesperadas {sorted(extras)}")
    return falhas


def main():
    falhas = []

    print("=" * 70)
    print("AUDITORIA DE QUALIDADE E RECONCILIACAO (RAW x TRUSTED)")
    print("=" * 70)

    # 1. Carregar origem (raw) e destino (trusted)
    df_raw_meta = pd.read_csv(io.BytesIO(ler_bytes_s3("raw/metadados.csv")), dtype=str)
    for col in df_raw_meta.columns:
        df_raw_meta[col] = df_raw_meta[col].str.strip()

    df_docs, schema_pq_docs = carregar_trusted_documentos()
    df_chunks, schemas_pq_chunks = carregar_trusted_chunks()

    # Amostra dos valores de vigencia_inicio e versao para inspecao
    print("\n[Inspecao rapida de valores em documentos]")
    print("  - vigencia_inicio (amostra):", df_docs["vigencia_inicio"].head(5).tolist())
    print("  - versao (unicos):", sorted(df_docs["versao"].dropna().unique().tolist()))
    print("  - status (unicos):", df_docs["status"].value_counts(dropna=False).to_dict())

    # VERIFICACAO 1: Contagem de registros
    print("\n[Verificacao 1 - Contagem de registros]")
    qtd_docs = len(df_docs)
    qtd_chunks = len(df_chunks)
    print(f"  - documentos: esperado=12 | atual={qtd_docs} -> {'OK' if qtd_docs == 12 else 'FALHA'}")
    print(f"  - chunks:     esperado=46 | atual={qtd_chunks} -> {'OK' if qtd_chunks == 46 else 'FALHA'}")
    print(f"  - chunks por status: {df_chunks['status'].value_counts().to_dict()}")
    if qtd_docs != 12:
        falhas.append(f"documentos: contagem esperada 12, obtida {qtd_docs}")
    if qtd_chunks != 46:
        falhas.append(f"chunks: contagem esperada 46, obtida {qtd_chunks}")

    # VERIFICACAO 2: Valores nulos e vazios
    falhas.extend(checar_nulos_e_vazios(df_docs, "documentos"))
    falhas.extend(checar_nulos_e_vazios(df_chunks, "chunks"))

    # VERIFICACAO 3: Duplicidade e integridade referencial
    print("\n[Verificacao 3 - Duplicidade e integridade referencial]")
    dup_doc_id = int(df_docs.duplicated(subset=["doc_id"]).sum())
    dup_chunks_pk = int(df_chunks.duplicated(subset=["doc_id", "secao"]).sum())
    dup_chunks_texto = int(df_chunks.duplicated(subset=["texto"]).sum())
    orfaos = sorted(set(df_chunks["doc_id"]) - set(df_docs["doc_id"]))
    sem_chunks = sorted(set(df_docs["doc_id"]) - set(df_chunks["doc_id"]))
    status_invalidos_docs = sorted(set(df_docs["status"]) - DOMINIO_STATUS)
    status_invalidos_chunks = sorted(set(df_chunks["status"]) - DOMINIO_STATUS)

    print(f"  - documentos duplicados por doc_id: {dup_doc_id}")
    print(f"  - chunks duplicados por (doc_id, secao): {dup_chunks_pk}")
    print(f"  - chunks com texto identico: {dup_chunks_texto}")
    print(f"  - chunks com doc_id orfao: {len(orfaos)} {orfaos}")
    print(f"  - documentos sem chunks: {len(sem_chunks)} {sem_chunks}")
    print(f"  - status fora do dominio: docs={status_invalidos_docs}, chunks={status_invalidos_chunks}")

    if dup_doc_id > 0:
        falhas.append(f"documentos possui {dup_doc_id} doc_id duplicados")
    if dup_chunks_pk > 0:
        falhas.append(f"chunks possui {dup_chunks_pk} chaves (doc_id, secao) duplicadas")
    if dup_chunks_texto > 0:
        falhas.append(f"chunks possui {dup_chunks_texto} textos duplicados")
    if orfaos:
        falhas.append(f"chunks possui doc_id orfaos: {orfaos}")
    if sem_chunks:
        falhas.append(f"documentos sem chunks: {sem_chunks}")
    if status_invalidos_docs or status_invalidos_chunks:
        falhas.append(f"status invalidos: docs={status_invalidos_docs}, chunks={status_invalidos_chunks}")

    # VERIFICACAO 4: Schema (Glue Catalog + Parquet)
    schema_glue_docs = obter_schema_glue("documentos")
    schema_glue_chunks = obter_schema_glue("chunks")
    falhas.extend(checar_schema(schema_glue_docs, CONTRATO_DOCUMENTOS, "documentos"))
    falhas.extend(checar_schema(schema_glue_chunks, CONTRATO_CHUNKS, "chunks"))

    print("\n[Schema fisico Parquet]")
    print("  - documentos.parquet:", {f.name: str(f.type) for f in schema_pq_docs})
    for chave, sch in schemas_pq_chunks.items():
        print(f"  - {chave}:", {f.name: str(f.type) for f in sch})

    # RECONCILIACAO RAW x TRUSTED
    print("\n" + "=" * 70)
    print("RECONCILIACAO RAW x TRUSTED (POR DOCUMENTO)")
    print("=" * 70)
    linhas_rec = []
    total_secoes_raw = 0
    for _, row in df_raw_meta.iterrows():
        doc_id = row["doc_id"]
        status = row["status"]
        arquivo = row["arquivo"]
        conteudo_md = ler_bytes_s3(f"raw/{arquivo}").decode("utf-8")
        secoes_raw = len(extrair_secoes_markdown(conteudo_md))
        total_secoes_raw += secoes_raw
        secoes_trusted = int((df_chunks["doc_id"] == doc_id).sum())
        linhas_rec.append(
            {
                "doc_id": doc_id,
                "status": status,
                "secoes_raw": secoes_raw,
                "secoes_trusted": secoes_trusted,
                "diferenca": secoes_trusted - secoes_raw,
            }
        )

    df_rec = pd.DataFrame(linhas_rec)
    print(df_rec.to_string(index=False))
    print("-" * 70)
    print(f"Total documentos: raw={len(df_raw_meta)} | trusted={len(df_docs)} | diff={len(df_docs) - len(df_raw_meta)}")
    print(f"Total secoes:     raw={total_secoes_raw} | trusted={len(df_chunks)} | diff={len(df_chunks) - total_secoes_raw}")

    print("\n" + "=" * 70)
    if falhas:
        print(f"RESULTADO FINAL: {len(falhas)} FALHA(S) DE QUALIDADE DETECTADA(S):")
        for idx, f in enumerate(falhas, 1):
            print(f"  {idx}. {f}")
    else:
        print("RESULTADO FINAL: TODAS AS VERIFICACOES APROVADAS (0 FALHAS)")
    print("=" * 70)


if __name__ == "__main__":
    main()